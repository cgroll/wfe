"""Project paths configuration.

All paths are resolved relative to the project root, making scripts runnable
from any working directory. Add a @property for each new data file introduced
in the pipeline.
"""

from pathlib import Path

# ~/research — sibling projects hold reference data used by this project
# (read-only; see book/markdown/data-inventory.md and project.yaml guardrails)
RESEARCH_ROOT = Path(__file__).resolve().parents[2]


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

    # ------------------------------------------------------------------ #
    # External reference data (sibling projects, read-only)               #
    # ------------------------------------------------------------------ #
    # Verified local holdings — see book/markdown/data-inventory.md.
    # References into other projects; never write here.

    @property
    def external_era5_z500_6h(self) -> Path:
        """ERA5 Z500 6-hourly, yearly zarrs 1979-2019 (sibling-project-c)."""
        return RESEARCH_ROOT / "sibling-project-c/data/downloads/era5/z500_6h_years"

    @property
    def external_era5_de_hourly(self) -> Path:
        """ERA5 Germany hourly, monthly NetCDFs 2018-10..2026-03 (sibling-project-b)."""
        return RESEARCH_ROOT / "sibling-project-b/data/inputs/era5_de_hourly"

    @property
    def external_ifs_ext_de(self) -> Path:
        """IFS Extended Range Germany, one NetCDF per init date 2022-03..2026-06 (sibling-project-b)."""
        return RESEARCH_ROOT / "sibling-project-b/data/inputs/swst/ifs_ext_de"

    @property
    def external_ifs_ens_de(self) -> Path:
        """IFS ENS Germany (sibling-project-b)."""
        return RESEARCH_ROOT / "sibling-project-b/data/inputs/swst/ifs_ens_de"

    # ------------------------------------------------------------------ #
    # Example data files — placeholders, replaced by the first real stages #
    # ------------------------------------------------------------------ #

    @property
    def example_raw_file(self) -> Path:
        """Raw example dataset (parquet)."""
        return self.downloads_path / "example_data.parquet"

    @property
    def example_processed_file(self) -> Path:
        """Processed example dataset (parquet)."""
        return self.processed_data_path / "example_processed.parquet"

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
