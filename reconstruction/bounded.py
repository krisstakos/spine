"""Bound temporary CPU Conv3d workspace without changing nnU-Net's patch, context or normalization."""

import math


def enable(limit_mib=256):
    import torch
    from torch import nn
    from torch.nn import functional as F

    original = nn.Conv3d.forward

    def forward(module, x):
        if (
            x.device.type != "cpu"
            or x.ndim != 5
            or torch.is_grad_enabled()
            or module.padding_mode != "zeros"
            or isinstance(module.padding, str)
        ):
            return original(module, x)
        k, s, p, d = module.kernel_size, module.stride, module.padding, module.dilation
        n, c, depth, h, w = x.shape
        # CPU slow_conv3d can expand a single 3x3x3 decoder operation to
        # tens of GiB. Tile only the output depth of that linear operation.
        plane = n * c * math.prod(k) * h * w * x.element_size()
        slab = max(1, int(limit_mib * 1024**2 / plane))
        kernel = 1 + (k[0] - 1) * d[0]
        length = 1 + (depth + 2 * p[0] - kernel) // s[0]
        if length <= slab or math.prod(k) == 1:
            return original(module, x)
        for start in range(0, length, slab):
            end = min(start + slab, length)
            lo = start * s[0] - p[0]
            hi = (end - 1) * s[0] - p[0] + kernel
            block = x[:, :, max(lo, 0) : min(hi, depth)]
            if lo < 0 or hi > depth:
                block = F.pad(block, (0, 0, 0, 0, max(-lo, 0), max(hi - depth, 0)))
            y = F.conv3d(
                block.contiguous(), module.weight, module.bias, s, (0, *p[1:]), d, module.groups
            )
            if start == 0:
                output = y.new_empty(n, y.shape[1], length, y.shape[3], y.shape[4])
            output[:, :, start:end].copy_(y)
        return output

    nn.Conv3d.forward = forward
    return original


if __name__ == "__main__":
    import torch

    torch.manual_seed(7)
    torch.set_num_threads(3)
    with torch.inference_mode():
        direct = enable(0.89)
        for k, s, p, d in [
            (3, 1, 1, 1),
            (3, 2, 1, 1),
            (3, 1, 2, 2),
            ((3, 3, 1), (2, 2, 1), (1, 1, 0), 1),
            (1, 1, 0, 1),
        ]:
            conv = torch.nn.Conv3d(8, 12, k, s, p, d)
            x = torch.randn(1, 8, 37, 17, 13)
            tiled = conv(x)
            untiled = direct(conv, x)
            torch.testing.assert_close(tiled, untiled, rtol=1e-5, atol=5e-6)
            print(k, s, "max abs", float((tiled - untiled).abs().max()))
