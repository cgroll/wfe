"""Project paths configuration.

All paths are resolved relative to the project root, making scripts runnable
from any working directory. Add a @property for each new data file introduced
in the pipeline.

External (outside-repo, read-only) data holdings are NOT hardcoded here:
logical keys are mapped to real absolute paths in the GITIGNORED local config
``wfe/external_paths.local.yaml`` (structure template, tracked:
``wfe/external_paths.example.yaml``). Every ``external_*`` property resolves
its path from that config via :func:`external_path` and raises a loud, clear
:class:`ExternalPathsError` when the config or the key is missing — never a
silent fallback to a wrong path. Reports display external sources through
:func:`display_path` (repo-relative or ``external://<key>``, never absolute).
"""

from __future__ import annotations

import os
from pathlib import Path

import yaml

# ~/research — derived from this file's location (override with the
# WFE_RESEARCH_ROOT env var). Kept for provenance/display only: external
# holdings no longer resolve through it — they come from the gitignored
# local config below, so no literal home path lives in tracked files.
RESEARCH_ROOT = Path(
    os.environ.get("WFE_RESEARCH_ROOT") or Path(__file__).resolve().parents[2]
)

# Repo-relative location of the gitignored local config (+ its tracked
# structure template), relative to the project root.
EXTERNAL_PATHS_CONFIG_RELPATH = Path("wfe") / "external_paths.local.yaml"
EXTERNAL_PATHS_EXAMPLE_RELPATH = Path("wfe") / "external_paths.example.yaml"


class ExternalPathsError(RuntimeError):
    """Local external-paths config missing/invalid or key not found — always
    raised with a hint how to fix the situation (never a silent fallback)."""


_external_paths_cache: dict[Path, dict[str, Path]] = {}


def _default_root() -> Path:
    """Project root derived from this file's location (<root>/wfe/paths.py)."""
    return Path(__file__).resolve().parents[1]


def load_external_paths(root: str | Path | None = None) -> dict[str, Path]:
    """Load the logical-key -> absolute-path mapping of the external holdings
    from the gitignored local config ``<root>/wfe/external_paths.local.yaml``.

    Raises :class:`ExternalPathsError` with a fix-hint when the config is
    missing, unparseable, or maps a key to a non-absolute path. Results are
    cached per root.
    """
    root_path = Path(root).resolve() if root is not None else _default_root()
    if root_path in _external_paths_cache:
        return _external_paths_cache[root_path]
    config = root_path / EXTERNAL_PATHS_CONFIG_RELPATH
    if not config.exists():
        raise ExternalPathsError(
            f"local external-paths config missing: {config}\n"
            f"Copy {root_path / EXTERNAL_PATHS_EXAMPLE_RELPATH} to {config} and fill in\n"
            "the real absolute paths of your local read-only external holdings\n"
            "(the file is gitignored via *.local.yaml, so local paths never enter\n"
            "the repo). See wfe/external_paths.example.yaml for the key structure."
        )
    try:
        data = yaml.safe_load(config.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise ExternalPathsError(f"invalid YAML in {config}: {e}") from e
    if not isinstance(data, dict) or not data or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in data.items()
    ):
        raise ExternalPathsError(
            f"invalid structure in {config}: expected a non-empty mapping of"
            " logical key (str) -> absolute path (str)"
        )
    paths = {k: Path(v) for k, v in data.items()}
    for key, value in paths.items():
        if not value.is_absolute():
            raise ExternalPathsError(
                f"key {key!r} in {config} must map to an ABSOLUTE path, got {value!r}"
            )
    _external_paths_cache[root_path] = paths
    return paths


def external_path(key: str, *, root: str | Path | None = None) -> Path:
    """Absolute path of an external holding by logical key.

    Loud (:class:`ExternalPathsError`) when the local config or the key is
    missing — no silent fallback to a wrong path.
    """
    paths = load_external_paths(root)
    if key not in paths:
        root_path = Path(root).resolve() if root is not None else _default_root()
        raise ExternalPathsError(
            f"key {key!r} not found in {root_path / EXTERNAL_PATHS_CONFIG_RELPATH}"
            f" (available keys: {sorted(paths)}) — add it to the gitignored local"
            " config (structure: wfe/external_paths.example.yaml)."
        )
    return paths[key]


def display_path(path: str | Path, *, root: str | Path | None = None) -> str:
    """Report-safe display form of a path — never an absolute local path.

    - non-filesystem sources (``gs://``, ``synthetic://``, ``external://`` …)
      pass through unchanged;
    - paths inside the project root become repo-relative (``data/raw/…``);
    - paths inside a configured external holding become
      ``external://<key>[/<relative-part>]`` (longest configured prefix wins);
    - anything else outside the root becomes ``<external>/<name>`` — a clearly
      marked placeholder, never the absolute local path (reports are
      Git-tracked, so local structure must not leak into them).
    """
    s = str(path)
    if "://" in s:
        return s
    root_path = Path(root).resolve() if root is not None else _default_root()
    p = Path(s)
    candidate = p if p.is_absolute() else root_path / p
    resolved = candidate.resolve()
    try:
        return resolved.relative_to(root_path).as_posix()
    except ValueError:
        pass
    try:
        externals = load_external_paths(root_path)
    except ExternalPathsError:
        externals = {}
    best_key: str | None = None
    best_base: Path | None = None
    best_rel = Path(".")
    for key, base in externals.items():
        base_resolved = base.resolve()
        try:
            rel = resolved.relative_to(base_resolved)
        except ValueError:
            continue
        if best_base is None or len(base_resolved.parts) > len(best_base.parts):
            best_key, best_base, best_rel = key, base_resolved, rel
    if best_key is not None:
        rel_str = best_rel.as_posix()
        return f"external://{best_key}" + (f"/{rel_str}" if rel_str != "." else "")
    return f"<external>/{p.name}"


class ProjPaths:
    """Centralized project paths.

    The root is inferred from the location of this file (wfe/), so scripts
    run correctly regardless of the working directory they are invoked from.
    """

    def __init__(self):
        self._pkg_path = Path(__file__).resolve().parent  # wfe/
        self._project_path = self._pkg_path.parent        # project root

    # ------------------------------------------------------------------ #
    # Top-level directories                                                #
    # ------------------------------------------------------------------ #

    @property
    def project_path(self) -> Path:
        """Root project directory."""
        return self._project_path

    @property
    def pkg_path(self) -> Path:
        """Source package directory (wfe/)."""
        return self._pkg_path

    @property
    def pipeline_path(self) -> Path:
        """Pipeline scripts directory."""
        return self._project_path / "pipeline"

    # ------------------------------------------------------------------ #
    # Data directories                                                     #
    # ------------------------------------------------------------------ #

    @property
    def data_path(self) -> Path:
        """Main data directory."""
        return self._project_path / "data"

    @property
    def downloads_path(self) -> Path:
        """Raw downloaded data."""
        return self.data_path / "downloads"

    @property
    def processed_data_path(self) -> Path:
        """Processed/transformed data."""
        return self.data_path / "processed"

    @property
    def raw_data_path(self) -> Path:
        """Raw downloaded data at readable paths (ADR-002 layout: data/raw/)."""
        return self.data_path / "raw"

    @property
    def catalog_path(self) -> Path:
        """Git-tracked data catalog manifest: name -> path -> SHA256 (ADR-002/ADR-003)."""
        return self.data_path / "catalog.yaml"

    @property
    def cloud_mirror_path(self) -> Path:
        """Local directory standing in for the cloud bucket (T-002 stand-in;
        default --cloud-root of tools/catalog_sync.py). Gitignored."""
        return self.data_path / "cloud"

    @property
    def latest_pointer_path(self) -> Path:
        """Directory of .path pointer files written by wfe/catalog.resolve()
        (ADR-003 download-stage step 7)."""
        return self.raw_data_path / ".latest"

    @property
    def demo_synthetic_t2m_store(self) -> Path:
        """Local Zarr store of the T-002 demo dataset
        (data/raw/demo_synthetic_t2m.zarr); used as the registration fallback
        in pipeline/01_download_catalog_demo.py."""
        return self.raw_data_path / "demo_synthetic_t2m.zarr"

    # ------------------------------------------------------------------ #
    # T-003 WB2 replication datasets (catalog names in data/catalog.yaml) #
    # ------------------------------------------------------------------ #

    @property
    def wb2_ifs_ens_t2m_2022_store(self) -> Path:
        """IFS ENS T2M 2022 ensemble-mean forecasts, WB2 240x121 subset
        (data/raw/wb2_ifs_ens_t2m_2022.zarr; catalog: wb2_ifs_ens_t2m_2022)."""
        return self.raw_data_path / "wb2_ifs_ens_t2m_2022.zarr"

    @property
    def wb2_era5_t2m_2022_store(self) -> Path:
        """ERA5 T2M truth 2022 (+ lead-time buffer) and land_sea_mask, WB2
        240x121 subset (data/raw/wb2_era5_t2m_2022.zarr; catalog:
        wb2_era5_t2m_2022)."""
        return self.raw_data_path / "wb2_era5_t2m_2022.zarr"

    @property
    def wb2_reference_nc(self) -> Path:
        """Published WB2 reference result (data/raw/wb2_ref_ens_mean_vs_era5_240x121_2022.nc;
        catalog: wb2_ref_ens_mean_vs_era5_240x121_2022)."""
        return self.raw_data_path / "wb2_ref_ens_mean_vs_era5_240x121_2022.nc"

    @property
    def wb2_replication_per_init_mse_nc(self) -> Path:
        """Per-init-time per-region per-lead spatial MSE of the T-003
        evaluation (data/processed/wb2_ifs_ens_t2m_2022_per_init_mse.nc)."""
        return self.processed_data_path / "wb2_ifs_ens_t2m_2022_per_init_mse.nc"

    @property
    def wb2_replication_results_nc(self) -> Path:
        """T-003 result: our RMSE/MSE curve vs the published reference, per
        region and lead time (data/processed/wb2_ifs_ens_t2m_2022_rmse_vs_reference.nc)."""
        return self.processed_data_path / "wb2_ifs_ens_t2m_2022_rmse_vs_reference.nc"

    @property
    def wb2_replication_report_md(self) -> Path:
        """T-003 comparison report (output/reports/wb2_replication_report.md)."""
        return self.reports_path / "wb2_replication_report.md"

    @property
    def wb2_replication_grid_report_md(self) -> Path:
        """T-003 grid-assertion report, written BEFORE any metric
        (output/reports/wb2_replication_grid_checks.md)."""
        return self.reports_path / "wb2_replication_grid_checks.md"

    # ------------------------------------------------------------------ #
    # T-004 Brier / event-definition datasets (catalog names in data/catalog.yaml) #
    # ------------------------------------------------------------------ #

    @property
    def wb2_ifs_ens_members_europe_store(self) -> Path:
        """IFS ENS T2M **member-level** forecasts (50 members), WB2 europe box
        subset (data/raw/wb2_ifs_ens_t2m_members_europe_2022m01.zarr; catalog:
        wb2_ifs_ens_t2m_members_europe_2022m01)."""
        return self.raw_data_path / "wb2_ifs_ens_t2m_members_europe_2022m01.zarr"

    @property
    def wb2_era5_truth_europe_store(self) -> Path:
        """ERA5 T2M truth for the T-004 evaluation period (init range + max
        lead), WB2 europe box (data/raw/wb2_era5_t2m_europe_2022m01_truth.zarr;
        catalog: wb2_era5_t2m_europe_2022m01_truth)."""
        return self.raw_data_path / "wb2_era5_t2m_europe_2022m01_truth.zarr"

    @property
    def wb2_era5_clim_europe_store(self) -> Path:
        """ERA5 T2M climatology subset 1991-2020 (6-hourly), WB2 europe box
        (data/raw/wb2_era5_t2m_europe_clim_1991_2020.zarr; catalog:
        wb2_era5_t2m_europe_clim_1991_2020). Input for the own p10 quantile
        climatology."""
        return self.raw_data_path / "wb2_era5_t2m_europe_clim_1991_2020.zarr"

    @property
    def t004_p10_climatology_store(self) -> Path:
        """Own p10 quantile climatology of T2M, 1991-2020, europe box, per
        grid point x canonical day-of-year x synoptic hour (D-001);
        catalog-registered artifact
        (data/processed/era5_t2m_p10_climatology_europe_1991_2020.zarr;
        catalog: era5_t2m_p10_climatology_europe_1991_2020)."""
        return self.processed_data_path / "era5_t2m_p10_climatology_europe_1991_2020.zarr"

    @property
    def t004_event_thresholds_nc(self) -> Path:
        """T-004 event-definition artifact: threshold fields per
        init x lead x grid point for both event variants (p10 quantile +
        absolute frost 273.15 K)
        (data/processed/t004_event_thresholds_europe_2022m01.nc)."""
        return self.processed_data_path / "t004_event_thresholds_europe_2022m01.nc"

    @property
    def t004_brier_per_lead_nc(self) -> Path:
        """T-004 result: Brier score + event base rate per lead time for both
        event variants, plus per-grid-point event frequency maps
        (data/processed/t004_brier_per_lead.nc)."""
        return self.processed_data_path / "t004_brier_per_lead.nc"

    @property
    def t004_reliability_bins_nc(self) -> Path:
        """T-004 result: reliability-diagram bin statistics per lead-time
        group for both event variants (data/processed/t004_reliability_bins.nc)."""
        return self.processed_data_path / "t004_reliability_bins.nc"

    @property
    def t004_grid_report_md(self) -> Path:
        """T-004 grid-assertion report, written BEFORE any metric
        (output/reports/t004_grid_checks.md)."""
        return self.reports_path / "t004_grid_checks.md"

    @property
    def t004_brier_report_md(self) -> Path:
        """T-004 Brier report incl. the written event-definition comparison
        (output/reports/t004_brier_report.md)."""
        return self.reports_path / "t004_brier_report.md"

    # ------------------------------------------------------------------ #
    # T-005 Germany-mean p10 analysis (external local holdings, read-only) #
    # ------------------------------------------------------------------ #

    @property
    def t005_germany_mean_daily_nc(self) -> Path:
        """T-005: Germany-mean T2M series from both local sources, 6-hourly
        area-weighted spatial means + daily means (00-24 UTC), in K
        (data/processed/t005_germany_mean_daily_t2m.nc)."""
        return self.processed_data_path / "t005_germany_mean_daily_t2m.nc"

    @property
    def t005_p10_climatology_nc(self) -> Path:
        """T-005: p10 climatology of the Germany-mean DAILY T2M per canonical
        day-of-year, main window 1991-2020 + sensitivity windows, in K
        (data/processed/t005_p10_germany_mean_daily_climatology.nc)."""
        return self.processed_data_path / "t005_p10_germany_mean_daily_climatology.nc"

    @property
    def t005_below_p10_nc(self) -> Path:
        """T-005: below-p10 analysis — per-year/per-month counts, season
        shares, longest spells, source-comparison statistics
        (data/processed/t005_below_p10_analysis.nc)."""
        return self.processed_data_path / "t005_below_p10_analysis.nc"

    @property
    def t005_grid_report_md(self) -> Path:
        """T-005 grid/input-assertion report, written BEFORE any metric
        (output/reports/t005_grid_checks.md)."""
        return self.reports_path / "t005_grid_checks.md"

    @property
    def t005_report_md(self) -> Path:
        """T-005 report: p10 values, below-p10 findings, example-year
        recommendation (output/reports/t005_p10_germany_mean_report.md)."""
        return self.reports_path / "t005_p10_germany_mean_report.md"

    # ------------------------------------------------------------------ #
    # T-006 IFS ENS vs IFS Extended Range RMSE (external local holdings)   #
    # ------------------------------------------------------------------ #

    @property
    def t006_germany_mean_series_nc(self) -> Path:
        """T-006: per-init per-lead-day Germany-mean daily T2M series for ENS
        mean/control (fine 35x37 grid + coarse 6x7 Ext-point subset), Ext
        mean/control (native 6x7), and the ERA5 truth daily series on both
        grids (data/processed/t006_germany_mean_series.nc)."""
        return self.processed_data_path / "t006_germany_mean_series.nc"

    @property
    def t006_paired_rmse_nc(self) -> Path:
        """T-006 result: paired RMSE per lead day (ENS vs Ext, days 1-15),
        Ext-only curve (days 16-46), Ext-ENS difference with bootstrap
        uncertainty, control-vs-mean extra, representativity statistics and
        per-init squared errors (data/processed/t006_paired_rmse_per_lead_day.nc)."""
        return self.processed_data_path / "t006_paired_rmse_per_lead_day.nc"

    @property
    def t006_grid_report_md(self) -> Path:
        """T-006 grid/input-assertion report, written BEFORE any metric
        (output/reports/t006_grid_checks.md)."""
        return self.reports_path / "t006_grid_checks.md"

    @property
    def t006_report_md(self) -> Path:
        """T-006 report: paired RMSE curves, Ext-ENS deviation answer,
        Ext-only tail, control-vs-mean (output/reports/t006_ens_vs_ext_report.md)."""
        return self.reports_path / "t006_ens_vs_ext_report.md"

    # ------------------------------------------------------------------ #
    # T-007 member-based Brier DE<p10: IFS ENS vs IFS Extended Range (WB2) #
    # ------------------------------------------------------------------ #

    @property
    def t007_protocol_probe_store(self) -> Path:
        """T-007 protocol probe directory with three small WB2 subset Zarr
        stores (ext_raw.zarr, ext_daily.zarr, era5_truth.zarr) used to
        calibrate the undocumented Ext valid-time convention empirically
        (L-004) BEFORE the main download (data/raw/wb2_t007_protocol_probe/;
        catalog: wb2_t007_protocol_probe, directory fingerprint)."""
        return self.raw_data_path / "wb2_t007_protocol_probe"

    @property
    def wb2_ifs_ens_members_de_store(self) -> Path:
        """T-007: IFS ENS T2M member-level forecasts (50 members), WB2 240x121
        grid, T-005 Germany box subset (6 lat x 9 lon), 22 Mon/Thu 00 UTC inits
        2021-02-01..2021-04-15, lead days 1-15 (data/raw/wb2_ifs_ens_t2m_members_de_2021feb_apr.zarr;
        catalog: wb2_ifs_ens_t2m_members_de_2021feb_apr)."""
        return self.raw_data_path / "wb2_ifs_ens_t2m_members_de_2021feb_apr.zarr"

    @property
    def wb2_ifs_ext_members_de_store(self) -> Path:
        """T-007: IFS Extended Range T2M member-level forecasts (50 members,
        native 24 h mean product), WB2 240x121 grid, T-005 Germany box subset,
        same 22 inits, lead days 1-46 (data/raw/wb2_ifs_ext_t2m_members_de_2021feb_apr.zarr;
        catalog: wb2_ifs_ext_t2m_members_de_2021feb_apr)."""
        return self.raw_data_path / "wb2_ifs_ext_t2m_members_de_2021feb_apr.zarr"

    @property
    def wb2_era5_truth_de_store(self) -> Path:
        """T-007: ERA5 T2M truth for the T-007 valid-time range
        (2021-02-01 00:00..2021-05-30 18:00, 6-hourly), WB2 240x121 grid,
        T-005 Germany box subset (data/raw/wb2_era5_t2m_de_2021feb_may_truth.zarr;
        catalog: wb2_era5_t2m_de_2021feb_may_truth)."""
        return self.raw_data_path / "wb2_era5_t2m_de_2021feb_may_truth.zarr"

    @property
    def t007_protocol_checks_json(self) -> Path:
        """T-007 protocol-calibration evidence + decision (machine-readable;
        output/reports/t007_protocol_checks.json). Read by the download stage."""
        return self.reports_path / "t007_protocol_checks.json"

    @property
    def t007_protocol_checks_md(self) -> Path:
        """T-007 protocol-calibration report (output/reports/t007_protocol_checks.md)."""
        return self.reports_path / "t007_protocol_checks.md"

    @property
    def t007_preflight_plan_json(self) -> Path:
        """T-007 main-download pre-flight plan (exact planned transfer per
        dataset, init set, lead ranges, truth window, budget;
        output/reports/t007_preflight_plan.json)."""
        return self.reports_path / "t007_preflight_plan.json"

    @property
    def t007_germany_mean_member_series_nc(self) -> Path:
        """T-007: per-init per-lead-day per-member Germany-mean daily T2M
        series for both models + ERA5 truth daily series + p10 thresholds +
        event occurrences (data/processed/t007_germany_mean_member_series.nc)."""
        return self.processed_data_path / "t007_germany_mean_member_series.nc"

    @property
    def t007_brier_per_lead_day_nc(self) -> Path:
        """T-007 result: Brier / BSS / base rates per lead day for both models,
        paired Ext-ENS differences with bootstrap CIs on common lead days,
        per-init per-lead-day probabilities and occurrences
        (data/processed/t007_brier_per_lead_day.nc)."""
        return self.processed_data_path / "t007_brier_per_lead_day.nc"

    @property
    def t007_reliability_bins_nc(self) -> Path:
        """T-007 result: reliability-diagram bin statistics per model and lead
        group (data/processed/t007_reliability_bins.nc)."""
        return self.processed_data_path / "t007_reliability_bins.nc"

    @property
    def t007_grid_report_md(self) -> Path:
        """T-007 grid/input-assertion report, written BEFORE any metric
        (output/reports/t007_grid_checks.md)."""
        return self.reports_path / "t007_grid_checks.md"

    @property
    def t007_grid_report_json(self) -> Path:
        """T-007 grid/input-assertion report, machine-readable
        (output/reports/t007_grid_checks.json)."""
        return self.reports_path / "t007_grid_checks.json"

    @property
    def t007_report_md(self) -> Path:
        """T-007 report: Brier/BSS/reliability curves, paired model comparison,
        Ext-only tail, written comparison (output/reports/t007_brier_ens_vs_ext_report.md)."""
        return self.reports_path / "t007_brier_ens_vs_ext_report.md"

    # ------------------------------------------------------------------ #
    # T-009 ROC-AUC vs Brier (incl. Murphy decomposition) on T-007 data   #
    # ------------------------------------------------------------------ #

    @property
    def t009_auc_vs_brier_nc(self) -> Path:
        """T-009 result: ROC-AUC per lead day (with bootstrap CIs) and pooled,
        Murphy decomposition (REL/RES/UNC) per lead group, head-to-head
        AUC/BS/BSS arrays, the labeled synthetic monotone-recalibration
        divergence demo, and the clearly-labeled grid-point-wise variant
        (data/processed/t009_auc_vs_brier.nc)."""
        return self.processed_data_path / "t009_auc_vs_brier.nc"

    @property
    def t009_grid_report_md(self) -> Path:
        """T-009 grid/input-assertion report, written BEFORE any metric
        (output/reports/t009_grid_checks.md)."""
        return self.reports_path / "t009_grid_checks.md"

    @property
    def t009_grid_report_json(self) -> Path:
        """T-009 grid/input-assertion report, machine-readable
        (output/reports/t009_grid_checks.json)."""
        return self.reports_path / "t009_grid_checks.json"

    @property
    def t009_report_md(self) -> Path:
        """T-009 report: AUC vs BS/BSS head-to-head, Murphy components,
        demonstrated divergence case, verified written answer to the user
        hypothesis (output/reports/t009_auc_vs_brier_report.md)."""
        return self.reports_path / "t009_auc_vs_brier_report.md"

    # ------------------------------------------------------------------ #
    # Output directories                                                   #
    # ------------------------------------------------------------------ #

    @property
    def output_path(self) -> Path:
        """Generated outputs root."""
        return self._project_path / "output"

    @property
    def images_path(self) -> Path:
        """Chart/figure images saved by pipeline scripts."""
        return self.output_path / "images"

    @property
    def reports_path(self) -> Path:
        """Report files."""
        return self.output_path / "reports"

    @property
    def experiments_path(self) -> Path:
        """Experiment folders (experiments/EXP-xxx/)."""
        return self._project_path / "experiments"

    @property
    def exp003_calibration_output_path(self) -> Path:
        """Output folder of the EXP-003 WB2 protocol-calibration experiment
        (experiments/EXP-003-wb2-protocol-calibration/output/). Holds the
        init-range scan and region-identification evidence that the T-003
        evaluation stage constants and the comparison notebook rely on.
        Resolved via the project root, never CWD-relative."""
        return self.experiments_path / "EXP-003-wb2-protocol-calibration" / "output"

    # ------------------------------------------------------------------ #
    # External reference data (outside-repo holdings, read-only)         #
    # ------------------------------------------------------------------ #
    # Verified local holdings — see book/markdown/data-inventory.md.
    # References into other projects; never write here. Every property
    # resolves its real absolute path from the GITIGNORED local config
    # wfe/external_paths.local.yaml via the logical key named in the
    # docstring (structure template: wfe/external_paths.example.yaml).
    # Missing config or key -> loud ExternalPathsError, no silent fallback.

    def _external(self, key: str) -> Path:
        """Resolve an external holding's real path from the local config."""
        return external_path(key, root=self._project_path)

    @property
    def external_era5_z500_6h(self) -> Path:
        """ERA5 Z500 6-hourly, yearly zarrs 1979-2019 (local config key:
        era5_z500_6h; sibling-project-c). Read-only."""
        return self._external("era5_z500_6h")

    @property
    def external_era5_de_hourly(self) -> Path:
        """ERA5 Germany hourly, monthly NetCDFs 2018-10..2026-03 (local config
        key: era5_de_hourly; sibling-project-b). Read-only."""
        return self._external("era5_de_hourly")

    @property
    def external_ifs_ext_de(self) -> Path:
        """IFS Extended Range Germany, one NetCDF per init date 2022-03..2026-06
        (local config key: ifs_ext_de; sibling-project-b). Read-only."""
        return self._external("ifs_ext_de")

    @property
    def external_ifs_ens_de(self) -> Path:
        """IFS ENS Germany (local config key: ifs_ens_de; sibling-project-b).
        Read-only."""
        return self._external("ifs_ens_de")

    @property
    def external_wb2_t2m_de_6h(self) -> Path:
        """WB2 ERA5 T2M Germany subset, 6-hourly 1979-2022, 6 lat x 9 lon
        (47.99-55.5 N, 3-15 E), units K (local config key: wb2_t2m_de_6h;
        sibling-project-b, read-only; T-005 long climatology record)."""
        return self._external("wb2_t2m_de_6h")

    @property
    def external_era5_de_6h(self) -> Path:
        """ERA5 Germany T2M (plus WS10), 6-hourly 2018-10..2026-07,
        35 lat x 37 lon (47-55.5 N, 6-15 E), units degC (local config key:
        era5_de_6h; sibling-project-b, read-only; T-005 recent-years record)."""
        return self._external("era5_de_6h")

    # Old predecessor-prototype (sibling-project-a) artifacts — read-only.
    # The europe climatology artifact is the L-001 failure case (missing
    # longitude normalization + float noise); the grid checks must flag it
    # loudly (T-001).

    @property
    def external_prototype_climatology_europe(self) -> Path:
        """OLD predecessor-prototype climatology artifact (L-001 failure case:
        lon 0..42, noisy floats; local config key:
        prototype_climatology_europe). Read-only."""
        return self._external("prototype_climatology_europe")

    @property
    def external_prototype_forecast_pangu_europe(self) -> Path:
        """OLD predecessor-prototype Pangu Europe forecast artifact (normalized
        lon -12..42; local config key: prototype_forecast_pangu_europe).
        Read-only."""
        return self._external("prototype_forecast_pangu_europe")

    @property
    def external_prototype_observations_europe(self) -> Path:
        """OLD predecessor-prototype ERA5 Europe observations artifact
        (normalized lon -12..42; local config key:
        prototype_observations_europe). Read-only."""
        return self._external("prototype_observations_europe")

    # ------------------------------------------------------------------ #
    # Reports                                                             #
    # ------------------------------------------------------------------ #

    @property
    def grid_check_report_md(self) -> Path:
        """Grid/consistency check report (Markdown, human-readable)."""
        return self.reports_path / "grid_check_report.md"

    @property
    def grid_check_report_json(self) -> Path:
        """Grid/consistency check report (JSON, machine-readable)."""
        return self.reports_path / "grid_check_report.json"

    # ------------------------------------------------------------------ #
    # Helpers                                                              #
    # ------------------------------------------------------------------ #

    def ensure_directories(self) -> None:
        """Create all standard directories if they do not yet exist."""
        dirs = [
            self.downloads_path,
            self.processed_data_path,
            self.images_path,
            self.reports_path,
        ]
        for d in dirs:
            d.mkdir(parents=True, exist_ok=True)
