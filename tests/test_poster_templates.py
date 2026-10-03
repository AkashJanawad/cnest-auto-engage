from pathlib import Path

import pytest
from PIL import Image, ImageChops

from src.python.daily_digest import TERMS
from src.python.poster_generator import PosterGenerator, APPROVED_TEMPLATES, TEMPLATE_PROFILES

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('template', APPROVED_TEMPLATES)
def test_new_template_preserves_shape_and_writes_only_inside_panel(template, tmp_path):
    generator = PosterGenerator(str(ROOT / 'assets/templates'), str(ROOT / 'assets/fonts'), str(tmp_path))
    meaning = max((meaning for _, meaning in TERMS), key=len)
    path = generator.generate(template, 'STARTUP_TERM', 'Customer Discovery', meaning, 'preview')
    assert path is not None
    output = Image.open(path).convert('RGB')
    original = Image.open(ROOT / 'assets/templates' / template).convert('RGBA')
    assert output.size == (1080, round(1080 * original.height / original.width))
    baseline = original.resize(output.size, Image.Resampling.LANCZOS).convert('RGB')
    changes = ImageChops.difference(output, baseline).getbbox()
    assert changes is not None
    safe = generator._rect(TEMPLATE_PROFILES[template]['content'])
    assert changes[0] >= safe[0] and changes[1] >= safe[1]
    assert changes[2] <= safe[2] and changes[3] <= safe[3]


def test_template_rotation_uses_new_filenames_and_avoids_last(tmp_path):
    generator = PosterGenerator(str(ROOT / 'assets/templates'), 'assets/fonts', str(tmp_path))
    for previous in APPROVED_TEMPLATES:
        assert generator.select_template(previous) in set(APPROVED_TEMPLATES) - {previous}
