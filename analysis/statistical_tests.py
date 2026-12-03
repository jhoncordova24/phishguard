"""Contraste pretest (O1) vs. postest (O2) para el Capítulo 5 (OE3).

O1: CSV del pretest, una fila por unidad (o varias, que se suman), con columnas
    unidad,ip,tiw      p. ej.  PC-LYB-01,3,10
O2: CSV de "Exportar CSV para Tesis / SPSS" del dashboard (o GET /reports/export.csv),
    filtrado al periodo del postest.

Las parejas se forman por unidad. Shapiro-Wilk sobre las diferencias decide entre la t de
Student pareada y Wilcoxon (alfa = 0,05).

    python analysis/statistical_tests.py --pretest o1.csv --postest phishguard_eventos.csv
"""

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ALPHA = 0.05
OUTPUT = Path(__file__).resolve().parent / "oe3_pretest_postest" / "resultados"
INDICATORS = {"tip": "TIP (%)", "ip": "IP (incidentes)", "tiw": "TIW (intentos)"}


def _read(path: Path, required: set[str]) -> pd.DataFrame:
    # sep=None detecta "," o ";" (Excel en español usa ";").
    data = pd.read_csv(path, sep=None, engine="python", encoding="utf-8-sig")
    data.columns = data.columns.str.strip()
    missing = required - set(data.columns)
    if missing:
        raise SystemExit(f"{path.name}: faltan las columnas {', '.join(sorted(missing))}")
    return data


def _with_tip(totals: pd.DataFrame) -> pd.DataFrame:
    # Misma definición que la API: TIP = IP / TIW * 100, y 0 si TIW = 0.
    totals["tip"] = np.where(totals.tiw > 0, totals.ip / totals.tiw.replace(0, 1) * 100, 0.0)
    return totals


def load_pretest(path: Path) -> pd.DataFrame:
    data = _read(path, {"unidad", "ip", "tiw"})
    if data[["unidad", "ip", "tiw"]].isna().any().any() or (data.ip < 0).any() or (data.ip > data.tiw).any():
        raise SystemExit("Pretest inválido: no se admiten vacíos, negativos ni ip > tiw")
    data["unidad"] = data.unidad.astype(str).str.strip().str.upper()
    return _with_tip(data.groupby("unidad")[["ip", "tiw"]].sum())


def load_postest(path: Path, unit: str) -> tuple[pd.DataFrame, int]:
    data = _read(path, {unit, "action_taken", "audit_status"})
    data["unidad"] = data[unit].astype(str).str.strip().str.upper()
    data["ip"] = (data.audit_status == "confirmed_fn").astype(int)
    data["tiw"] = (data.action_taken == "blocked").astype(int) + data.ip
    pending = int(((data.action_taken == "allowed") & (data.audit_status == "pending")).sum())
    return _with_tip(data.groupby("unidad")[["ip", "tiw"]].sum()), pending


def paired_test(before: np.ndarray, after: np.ndarray, alternative: str = "two-sided") -> dict:
    """alternative="greater" contrasta H1: O1 > O2 (reducción)."""
    before, after = np.asarray(before, float), np.asarray(after, float)
    if before.size < 3:
        raise ValueError("se necesitan al menos 3 parejas")
    diff = before - after
    result = {"n": int(diff.size), "mean_before": before.mean(), "mean_after": after.mean(),
              "mean_diff": diff.mean(), "normality_w": None, "normality_p": None,
              "test": None, "statistic": None, "p": None, "effect_name": None, "effect": None}
    if np.all(diff == 0):
        result["conclusion"] = "Todas las diferencias son cero: no hay prueba que aplicar."
        return result

    normal = False
    if np.ptp(diff) > 0:  # Shapiro no está definido para diferencias constantes
        result["normality_w"], result["normality_p"] = stats.shapiro(diff)
        normal = result["normality_p"] > ALPHA
    if normal:
        test = stats.ttest_rel(before, after, alternative=alternative)
        result.update(test="t de Student pareada", effect_name="d de Cohen (dz)",
                      effect=diff.mean() / diff.std(ddof=1))
    else:
        test = stats.wilcoxon(before, after, alternative=alternative)
        nonzero = diff[diff != 0]
        ranks = stats.rankdata(np.abs(nonzero))
        result.update(test="Rangos con signo de Wilcoxon", effect_name="correlación biserial de rangos",
                      effect=(ranks[nonzero > 0].sum() - ranks[nonzero < 0].sum()) / ranks.sum())
    result.update(statistic=float(test.statistic), p=float(test.pvalue))
    result["conclusion"] = ("Se rechaza H0: la diferencia es significativa."
                            if result["p"] < ALPHA else
                            "No se rechaza H0: no hay evidencia de una diferencia significativa.")
    return result


def _fmt(value, digits: int = 4) -> str:
    if value is None:
        return "—"
    return f"{value:.{digits}f}" if isinstance(value, float) else str(value)


def _table(header: list[str], rows: list[list]) -> str:
    lines = [header, ["---"] * len(header), *[[_fmt(c) for c in r] for r in rows]]
    return "\n".join("| " + " | ".join(line) + " |" for line in lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pretest", type=Path, required=True)
    parser.add_argument("--postest", type=Path, required=True)
    parser.add_argument("--unit", choices=["pc_code", "branch", "assigned_user"], default="pc_code",
                        help="columna del postest que identifica la unidad pareada")
    parser.add_argument("--alternative", choices=["two-sided", "greater"], default="two-sided",
                        help="greater: hipótesis unilateral de reducción (O1 > O2)")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()

    pre = load_pretest(args.pretest)
    post, pending = load_postest(args.postest, args.unit)
    pairs = pre.join(post, how="inner", suffixes=("_o1", "_o2"))
    warnings = []
    for label, units in (("sin eventos en el postest", pre.index.difference(post.index)),
                         ("sin datos de pretest", post.index.difference(pre.index))):
        if len(units):
            warnings.append(f"Excluidas ({label}): {', '.join(units)}.")
    if pending:
        warnings.append(f"{pending} URL permitidas siguen sin auditar: IP y TIP de O2 pueden estar "
                        "subestimados. Ejecute retrospective_audit.py antes del análisis final.")
    if len(pairs) < 3:
        sys.exit(f"Solo hay {len(pairs)} unidades emparejadas (mínimo 3).\n" + "\n".join(warnings))

    summary, normality = [], []
    for key, label in INDICATORS.items():
        before, after = pairs[f"{key}_o1"].to_numpy(float), pairs[f"{key}_o2"].to_numpy(float)
        r = paired_test(before, after, args.alternative)
        summary.append({"indicador": label, **r})
        for name, values in (("O1", before), ("O2", after), ("Diferencia O1-O2", before - after)):
            w, p = stats.shapiro(values) if np.ptp(values) > 0 else (None, None)
            normality.append([label, name, float(values.mean()), float(values.std(ddof=1)),
                              float(np.median(values)), None if w is None else float(w),
                              None if p is None else float(p)])

    report = "\n\n".join([
        "# Contraste pretest (O1) vs. postest (O2)",
        f"Unidades emparejadas: {len(pairs)} (por `{args.unit}`). α = {ALPHA}. "
        f"Contraste {'unilateral (O1 > O2)' if args.alternative == 'greater' else 'bilateral'}.",
        *[f"> **Aviso:** {w}" for w in warnings],
        "## Descriptivos y normalidad (Shapiro-Wilk)",
        _table(["Indicador", "Serie", "Media", "DE", "Mediana", "W", "p"], normality),
        "## Prueba de hipótesis",
        _table(["Indicador", "n", "Media O1", "Media O2", "Prueba", "Estadístico", "p",
                "Tamaño del efecto", "Decisión"],
               [[r["indicador"], r["n"], float(r["mean_before"]), float(r["mean_after"]), r["test"],
                 r["statistic"], None if r["p"] is None else f"{r['p']:.4g}",
                 None if r["effect"] is None else f"{r['effect_name']} = {r['effect']:.3f}",
                 r["conclusion"]] for r in summary]),
        "La normalidad que decide la prueba es la de las diferencias.",
    ]) + "\n"

    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "resumen_capitulo5.md").write_text(report, encoding="utf-8")
    pairs.to_csv(args.output / "pares_o1_o2.csv", encoding="utf-8-sig")
    pd.DataFrame(summary).to_csv(args.output / "contraste.csv", index=False, encoding="utf-8-sig")
    sys.stdout.reconfigure(encoding="utf-8")
    print(report)
    print(f"Archivos guardados en {args.output}")


if __name__ == "__main__":
    main()
