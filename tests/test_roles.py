"""Qué niveles de required_role ve cada rol."""

from guardrails.roles import Role, can_see_contact, visible_levels


def test_soporte_n1_solo_ve_lo_suyo():
    assert visible_levels(Role.SOPORTE_N1) == ["soporte_n1"]


def test_tecnico_campo_ve_lo_suyo_y_lo_de_soporte():
    assert set(visible_levels(Role.TECNICO_CAMPO)) == {"soporte_n1", "tecnico_campo"}


def test_ingenieria_lo_ve_todo():
    assert set(visible_levels(Role.INGENIERIA)) == {r.value for r in Role}


def test_contacto_solo_para_tecnico_campo_e_ingenieria():
    assert not can_see_contact(Role.SOPORTE_N1)
    assert can_see_contact(Role.TECNICO_CAMPO) and can_see_contact(Role.INGENIERIA)
