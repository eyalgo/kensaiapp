"""Product-level generation plans one coherent set and refuses every partial collision."""
from unittest.mock import create_autospec
import pytest
from kensai.domain.quality_support import QualitySupport
from kensai.ports.quality_support import QualitySource, QualityTarget, SupportCollision


def test_mixed_roots_generate_one_coherent_quality_set():
    source = create_autospec(QualitySource, spec_set=True, instance=True)
    target = create_autospec(QualityTarget, spec_set=True, instance=True)
    source.render.return_value = (
        ("tools/code_quality.pyz", b"bundle"),
        ("code-quality.json", b"config"),
    )
    target.read.return_value = None
    service = QualitySupport(source=source, target=target)
    first = service.plan((("Swift", ("app",)), ("Python", ("server",))))
    second = service.plan((("Python", ("server",)), ("Swift", ("app",))))
    assert first == second
    source.render.assert_called_with((("Python", ("server",)), ("Swift", ("app",))))
    target.write.assert_not_called()


def test_collision_refuses_complete_support_without_overwrite():
    source = create_autospec(QualitySource, spec_set=True, instance=True)
    target = create_autospec(QualityTarget, spec_set=True, instance=True)
    source.render.return_value = (("a", b"one"), ("b", b"two"))
    service = QualitySupport(source=source, target=target)
    target.read.side_effect = lambda name: b"one" if name == "a" else None
    with pytest.raises(SupportCollision, match="incomplete"):
        service.plan((("Python", (".",)),))
    target.write.assert_not_called()
    target.read.side_effect = lambda name: b"other"
    with pytest.raises(SupportCollision, match="conflicts"):
        service.plan((("Python", (".",)),))
    target.read.side_effect = lambda name: dict(source.render.return_value)[name]
    assert service.plan((("Python", (".",)),)).files == ()
