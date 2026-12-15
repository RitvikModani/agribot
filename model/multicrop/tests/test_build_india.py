import pathlib
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import build_india as b  # noqa: E402
import india_sets as s  # noqa: E402

SRC = s.Source("demo", "Demo", "demo", {}, "field")


def photo(seed: int) -> Image.Image:
    """A leaf-like picture: big smooth patches, not pixel noise (noise hashes are meaningless)."""
    rng = np.random.default_rng(seed)
    small = Image.fromarray(rng.integers(0, 255, (4, 6, 3), dtype=np.uint8))
    return small.resize((240, 160), Image.BICUBIC)


def save(tmp: pathlib.Path, name: str, img: Image.Image) -> pathlib.Path:
    p = tmp / name
    img.save(p, "PNG")
    return p


def run(tmp, rows):
    done = [b.resize((str(p), str(tmp / f"c{i}.jpg"))) for i, (p, *_) in enumerate(rows)]
    return b.split_rows(rows, done)


def test_a_photo_filed_under_two_diseases_is_dropped(tmp_path):
    a = save(tmp_path, "a.png", photo(1))
    a2 = tmp_path / "a_copy.png"
    a2.write_bytes(a.read_bytes())
    out = run(tmp_path, [(a, "Demo___Rust", SRC), (a2, "Demo___healthy", SRC)])
    assert out == []


def test_an_exact_copy_is_kept_once(tmp_path):
    a = save(tmp_path, "a.png", photo(1))
    a2 = tmp_path / "a_copy.png"
    a2.write_bytes(a.read_bytes())
    assert len(run(tmp_path, [(a, "Demo___Rust", SRC), (a2, "Demo___Rust", SRC)])) == 1


def test_turned_and_flipped_copies_land_in_the_same_split(tmp_path):
    rows = []
    for seed in range(30):
        img = photo(seed)
        rows.append((save(tmp_path, f"{seed}.png", img), "Demo___Rust", SRC))
        rows.append((save(tmp_path, f"{seed}_r.png", img.transpose(Image.Transpose.ROTATE_90)), "Demo___Rust", SRC))
        flipped = img.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        rows.append((save(tmp_path, f"{seed}_f.png", flipped), "Demo___Rust", SRC))
    out = run(tmp_path, rows)
    assert len(out) == 90
    cache_split = {name: split for name, _, _, split in out}
    for i in range(30):
        group = {cache_split[f"c{3 * i + k}.jpg"] for k in range(3)}
        assert len(group) == 1


def test_roboflow_copies_of_one_photo_stay_together(tmp_path):
    rows = []
    for seed in range(20):
        for k in range(3):  # three different edits of one source photo
            img = photo(1000 * seed + k)
            rows.append((save(tmp_path, f"leaf{seed}_jpg.rf.{k:032x}.png", img), "Demo___Rust", SRC))
    cache_split = {name: split for name, *_, split in run(tmp_path, rows)}
    for seed in range(20):
        assert len({cache_split[f"c{3 * seed + k}.jpg"] for k in range(3)}) == 1


def test_a_forced_split_wins(tmp_path):
    test_only = s.Source("t", "Demo", "demo", {}, "field", split="test")
    rows = [(save(tmp_path, f"{i}.png", photo(i)), "Demo___Rust", test_only) for i in range(10)]
    assert {split for *_, split in run(tmp_path, rows)} == {"test"}
