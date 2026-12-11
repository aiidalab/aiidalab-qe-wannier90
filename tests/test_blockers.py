"""Check that the Wannier90 settings block the submission for insulators."""

from aiidalab_qe_wannier90.model import Wannier90ConfigurationSettingsModel


def test_insulator_blocker_follows_electronic_type():
    """Switching to an insulator after selecting the plugin must block the submission."""
    model = Wannier90ConfigurationSettingsModel()
    model.include = True
    model.electronic_type = 'metal'
    model.update()
    assert not model.blockers

    model.electronic_type = 'insulator'
    assert len(model.blockers) == 1

    model.electronic_type = 'metal'
    assert not model.blockers


def test_no_blocker_when_plugin_not_selected():
    """An insulator does not block the submission if the plugin is not selected."""
    model = Wannier90ConfigurationSettingsModel()
    model.electronic_type = 'insulator'
    assert not model.blockers
