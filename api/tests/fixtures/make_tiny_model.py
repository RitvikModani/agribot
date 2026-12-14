"""Writes tests/fixtures/tiny_multicrop.onnx: a 4-label stand-in for a multicrop model (logits out, 0..255 in).

logits = mean(R, G, B over the image) @ W. A white image scores Chilli___healthy highest, a black one
Tomato___healthy (through the bias). Run once with `python tests/fixtures/make_tiny_model.py` (needs `onnx`).
"""
import pathlib

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper

HERE = pathlib.Path(__file__).parent
W = np.array([[0.0, 0.01, 0.03, 0.0], [0.0, 0.01, 0.03, 0.0], [0.0, 0.01, 0.03, 0.0]], dtype=np.float32)
B = np.array([3.0, 1.0, 0.0, 0.5], dtype=np.float32)
nodes = [
    helper.make_node("ReduceMean", ["image", "axes"], ["pooled"], keepdims=0),
    helper.make_node("MatMul", ["pooled", "W"], ["mm"]),
    helper.make_node("Add", ["mm", "B"], ["logits"]),
]
graph = helper.make_graph(
    nodes, "tiny", [helper.make_tensor_value_info("image", TensorProto.FLOAT, [None, 224, 224, 3])],
    [helper.make_tensor_value_info("logits", TensorProto.FLOAT, [None, 4])],
    [numpy_helper.from_array(np.array([1, 2], dtype=np.int64), "axes"), numpy_helper.from_array(W, "W"),
     numpy_helper.from_array(B, "B")])
model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 18)])
model.ir_version = 9
onnx.checker.check_model(model)
onnx.save(model, HERE / "tiny_multicrop.onnx")
