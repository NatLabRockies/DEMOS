import orca
import pandas as pd
from loguru import logger
from pydantic import BaseModel, Field
from typing import Annotated, Literal, Optional, Dict


class CSVTableSource(BaseModel):
    """"""

    file_type: Literal["csv"]
    #: Path to source file
    filepath: str
    #: Column in the file to be used as index (e.g. `person_id`)
    index_col: str
    #: Identifier of the table in orca
    table_name: str
    #: Delimiter character (pass down to pandas)
    delimiter: Optional[str] = None
    #: Apply custom casting to incoming values when reading CSV
    custom_dtype_casting: Optional[Dict[str, str]] = None

    def load_into_orca(self):
        logger.info(f"Loading CSV '{self.table_name}' table from {self.filepath}")
        df = pd.read_csv(
            self.filepath, delimiter=self.delimiter, dtype=self.custom_dtype_casting
        ).set_index(self.index_col)
        orca.add_table(self.table_name, df)


class H5TableSource(BaseModel):
    """"""

    file_type: Literal["h5"]
    #: Path to source file
    filepath: str
    #: key in the source HDF5 to be loaded
    h5_key: str
    #: Identifier of the table in orca
    table_name: str

    def load_into_orca(self):
        logger.info(
            f"Loading HDF5 '{self.table_name}' table from {self.filepath}/{self.h5_key}"
        )
        df = pd.read_hdf(self.filepath, key=self.h5_key)
        orca.add_table(self.table_name, df)


class ParquetTableSource(BaseModel):
    """"""

    file_type: Literal["parquet"]
    #: Path to source file
    filepath: str
    #: Identifier of the table in orca
    table_name: str
    #: Column in the file to be used as index (e.g. `person_id`), if not already indexed
    index_col: Optional[str] = None
    #: Subset of columns to load from the Parquet file
    columns: Optional[list[str]] = None
    #: Apply custom casting to incoming values after reading Parquet
    custom_dtype_casting: Optional[Dict[str, str]] = None

    def load_into_orca(self):
        logger.info(f"Loading Parquet '{self.table_name}' table from {self.filepath}")
        read_cols = self.columns
        if (
            read_cols is not None
            and self.index_col is not None
            and self.index_col not in read_cols
        ):
            read_cols = [*read_cols, self.index_col]
        try:
            df = pd.read_parquet(self.filepath, columns=read_cols)
        except ImportError as e:
            raise ImportError(
                "Reading Parquet tables requires 'pyarrow'. "
                "Install it with `pip install 'nrel.demos[parquet]'` or `pip install pyarrow`."
            ) from e
        if self.index_col is not None and df.index.name != self.index_col:
            df = df.set_index(self.index_col)
        if self.custom_dtype_casting:
            if df.index.name in self.custom_dtype_casting:
                df.index = df.index.astype(self.custom_dtype_casting[df.index.name])
            col_casts = {
                k: v for k, v in self.custom_dtype_casting.items() if k != df.index.name
            }
            if col_casts:
                df = df.astype(col_casts)
        orca.add_table(self.table_name, df)


DataSourceModel = Annotated[
    H5TableSource | CSVTableSource | ParquetTableSource,
    Field(discriminator="file_type"),
]
