import json
from datetime import date, datetime, timedelta

from app.adapters.fake_generator import sample_plan_json
from app.domain.models import LLMPlan
from app.domain.rules import PlanBudget, finalize, hard_violations

TODAY = date(2027, 1, 4)


def budget(days=28, hpw=10.0):
    return PlanBudget(TODAY, TODAY + timedelta(days=days), hpw)


def plan(weeks=4, hpw=10.0, **patch) -> LLMPlan:
    data = json.loads(sample_plan_json(weeks, hpw))
    for path, value in patch.items():
        w, t, field = path.split("__")
        data["weeks"][int(w)]["tasks"][int(t)][field] = value
    return LLMPlan.model_validate(data)


def test_derivados():
    assert budget(28).weeks_available == 4
    assert budget(30).weeks_available == 5  # ceil
    assert budget(28, 10).total_hours == 40


def test_plano_valido_nao_tem_violacoes():
    assert hard_violations(plan(), budget()) == []


def test_numero_de_semanas_errado():
    assert "exatamente 4" in hard_violations(plan(weeks=3), budget())[0]


def test_semana_acima_de_10_porcento():
    v = hard_violations(plan(**{"0__0__hours": 7}), budget())  # 7 + 5 = 12h > 11h
    assert any("semana 1 tem 12h" in x for x in v)


def test_semana_dentro_da_tolerancia():
    assert hard_violations(plan(**{"0__0__hours": 6}), budget()) == []  # 11h ok


def test_tarefa_curta_demais():
    v = hard_violations(plan(**{"1__0__hours": 0.1}), budget())
    assert any("0.1h" in x for x in v)


def test_finalize_recalcula_datas_numeracao_e_totais():
    p = plan()
    p.weeks[0].week_number = 7
    result = finalize(p, budget(days=24), plan_id="x", goal="g", now=datetime(2027, 1, 4))
    assert [w.week_number for w in result.weeks] == [1, 2, 3, 4]
    assert result.weeks[0].start_date == TODAY
    assert result.weeks[-1].end_date == TODAY + timedelta(days=24)  # cortada no prazo
    assert result.total_hours == 40
    assert "week_numbers_fixed" in result.warnings


def test_aviso_de_horas_subutilizadas():
    result = finalize(plan(hpw=4), budget(hpw=10), plan_id="x", goal="g", now=datetime.now())
    assert "underused_hours" in result.warnings
