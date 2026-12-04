import argparse
import contextlib
from pathlib import Path
from typing import Optional

import numpy as np
import orca
import pandas as pd
from config import get_config, load_config_file
from logging_logic import _StdoutToLoguru
from loguru import logger
from templates import modelmanager as mm


def _write_parquet_outputs(
    year: int, config, initial_index_names: dict[str, Optional[str]]
) -> None:
    year_dir = Path(config.output_dir) / f"year_{year}"
    year_dir.mkdir(parents=True, exist_ok=True)
    compression = (
        None
        if config.output_parquet_compression == "none"
        else config.output_parquet_compression
    )
    output_columns = config.output_columns or {}

    for table_name in config.output_tables:
        table = orca.get_table(table_name)
        index_name = table.index.name or initial_index_names.get(table_name)
        cols = output_columns.get(table_name)
        if cols is not None:
            missing = [c for c in cols if c not in table.columns and c != index_name]
            if missing:
                raise ValueError(
                    f"Unknown output_columns for table '{table_name}': {missing}"
                )
            ordered_cols = [c for c in cols if c != index_name]
            df = table.to_frame(columns=ordered_cols)[ordered_cols]
        else:
            df = table.local

        if df.index.name is None and index_name is not None:
            df = df.copy(deep=False)
            df.index = df.index.rename(index_name)

        write_index = df.index.name is not None
        target = year_dir / f"{table_name}.parquet"
        tmp = year_dir / f".{table_name}.parquet.tmp"
        try:
            df.to_parquet(tmp, compression=compression, index=write_index)
            tmp.replace(target)
        except ImportError as e:
            raise ImportError(
                "Writing Parquet outputs requires 'pyarrow'. "
                "Install it with `pip install 'nrel.demos[parquet]'` or `pip install pyarrow`."
            ) from e
        except Exception:
            tmp.unlink(missing_ok=True)
            raise
        logger.info(f"Wrote Parquet output {target} ({len(df)} rows)")


def run():
    # Load references and config
    import models
    import variables

    CONFIG = get_config()

    # Initialization
    mm.initialize(CONFIG.calibrated_models_dir)
    orca.add_table("run_times", pd.DataFrame())
    orca.add_table("marital_rebalanced", pd.DataFrame())
    orca.add_table("marital_status_output", pd.DataFrame())

    initial_index_names = {
        name: orca.get_table(name).index.name for name in orca.list_tables()
    }

    if CONFIG.random_seed is not None:
        np.random.seed(CONFIG.random_seed)

    # orca logs management, which by default are print statements.
    # This class allows us to capture all stdout and redirect it through
    # loguru with a custom and consistent format
    stdout_to_log = _StdoutToLoguru(level="INFO", prefix="[external/orca] ")
    with contextlib.redirect_stdout(stdout_to_log):
        orca.run(["validate_persons_table"])

        iter_vars = list(range(CONFIG.base_year + 1, CONFIG.forecast_year + 1, 1))
        if CONFIG.output_format == "parquet":
            for year in iter_vars:
                orca.run(
                    orca.get_injectable("sim_steps"),
                    data_out=None,
                    iter_vars=[year],
                    out_base_tables=[],
                    out_run_tables=[],
                    out_run_local=True,
                    out_interval=1,
                )
                _write_parquet_outputs(year, CONFIG, initial_index_names)
        else:
            from tables import HDF5ExtError

            # Execute DEMOS, add error handling for common IO error
            try:
                orca.run(
                    orca.get_injectable("sim_steps"),
                    data_out=CONFIG.output_fname,
                    iter_vars=iter_vars,
                    out_base_tables=[],
                    out_run_tables=CONFIG.output_tables,
                    out_run_local=True,
                    out_interval=1,
                )
            except HDF5ExtError as e:
                logger.error(
                    f"Error using the HDF5 interface. This typically occurs when the output file already exists and is corrupt. Try moving/renaming/deleting {CONFIG.output_fname}"
                )
                logger.error(e)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("-cfg", "--config_file", type=str, help="TOML config file")
    args = parser.parse_args()

    # Load config file
    load_config_file(args.config_file)
    run()
