import pytest

from gitfixture import CALC_SPEC, CalcRepo, make_calc_repo, make_mirror

pytest_plugins = ["pytester"]


@pytest.fixture(scope="session")
def calc(tmp_path_factory) -> CalcRepo:
    """A small project with a real bug fix: base -> fix -> later commit.

    Built once per session because git is slow to start on Windows. Tests must not change it;
    tests that need a variant build their own with ``make_calc_repo``.
    """
    return make_calc_repo(tmp_path_factory.mktemp("calc") / "calc")


@pytest.fixture(scope="session")
def mirror(calc, tmp_path_factory):
    """A bare clone of the calc project, standing in for the netaddr mirror."""
    return make_mirror(calc.path, tmp_path_factory.mktemp("mirror") / "mirror.git")


@pytest.fixture
def spec():
    return CALC_SPEC
