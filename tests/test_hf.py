import unittest

from truenames.hf import Hub


class ListingHub(Hub):
    """A real Hub whose API calls return a fixed /api/models listing."""

    def __init__(self, items):
        super().__init__(sleep=lambda s: None)
        self.items = items

    def _get(self, url, missing_ok=False):
        return self.items, {}


def item(repo, downloads, tags=()):
    return {"id": repo, "downloads": downloads, "pipeline_tag": "text-generation", "tags": list(tags)}


class TopModelsTest(unittest.TestCase):
    def test_skips_untagged_quant_copies_by_name(self):
        quants = ["AWQ", "GPTQ", "gguf", "FP8", "NVFP4", "MLX", "bnb-4bit", "int4", "INT8"]
        items = [item(f"lg/M-{q}" if i % 2 else f"lg/M_{q}", 1000 - i) for i, q in enumerate(quants)]
        items += [item("lg/M", 50), item("lg/M-Small", 40), item("lg/M-Tiny", 30)]
        top = ListingHub(items).top_models("lg", {"text-generation"}, 2)
        self.assertEqual(top, [("lg/M", 50), ("lg/M-Small", 40)])

    def test_keeps_names_that_only_contain_a_marker(self):
        items = [item("lg/MLX-Chat", 9), item("lg/AWQ-7B-Instruct", 8)]
        self.assertEqual([m for m, _ in ListingHub(items).top_models("lg", {"text-generation"}, 5)],
                         ["lg/MLX-Chat", "lg/AWQ-7B-Instruct"])

    def test_skips_tagged_quant_and_adapter_copies(self):
        items = [item("lg/M-q", 9, ["base_model:quantized:lg/M"]), item("lg/M-lora", 8, ["base_model:adapter:lg/M"]),
                 item("lg/M", 7)]
        self.assertEqual(ListingHub(items).top_models("lg", {"text-generation"}, 5), [("lg/M", 7)])


if __name__ == "__main__":
    unittest.main()
