"""Compare tiled and standard forward passes using real weights and small synthetic volumes."""

import gc


def run(root):
    import torch
    from bounded import enable
    from nnunetv2.inference.predict_from_raw_data import nnUNetPredictor

    torch.set_num_threads(3)
    torch.manual_seed(7)
    for step in (1, 2):
        (folder,) = (root / "reference/nnUNet/results").glob(f"Dataset10{step}_*/*/fold_0")
        predictor = nnUNetPredictor(
            device=torch.device("cpu"), perform_everything_on_device=False, use_mirroring=False
        )
        predictor.initialize_from_trained_model_folder(
            str(folder.parent), use_folds=[0], checkpoint_name="checkpoint_best.pth"
        )
        net = predictor.network
        net.load_state_dict(predictor.list_of_parameters[0])
        net.eval()
        with torch.inference_mode():
            x = torch.randn(1, step, 64, 64, 32)
            expected = net(x)
            original = enable(19)
            try:
                actual = net(x)
            finally:
                torch.nn.Conv3d.forward = original
            print(
                "Model",
                step,
                "peak logit difference",
                float((actual - expected).abs().max()),
                "different labels",
                int((expected.argmax(1) != actual.argmax(1)).sum()),
            )
            torch.testing.assert_close(actual, expected, rtol=0.0004, atol=0.0004)
            if not torch.equal(actual.argmax(1), expected.argmax(1)):
                raise RuntimeError("The tiled predictions changed labels.")
        del predictor, net
        gc.collect()
