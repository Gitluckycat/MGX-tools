# -*- coding: utf-8 -*-
"""
IoTDB Client - Database connection and SQL execution utility
"""

import asyncio
import io
import os
import socket
import sys
import uuid
import warnings
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

import pyarrow as pa
import pyarrow.parquet as pq

from metagpt.configs.iotdb_config import IoTDBConfig

# Suppress pandas timezone warning (printed directly by IoTDB SDK, not via warnings module)
warnings.filterwarnings("ignore", message="Timezone string.*cannot be recognized by pandas")


@contextmanager
def _suppress_stderr():
    """Context manager to suppress stderr output (for IoTDB SDK timezone warnings)"""
    original_stderr = sys.stderr
    sys.stderr = io.StringIO()
    try:
        yield
    finally:
        sys.stderr = original_stderr


# Suppress stdout/stderr during iotdb import (SDK prints timezone warnings directly)
with _suppress_stderr():
    from iotdb.Session import Session


@dataclass
class QueryResult:
    """Query result container"""

    columns: List[str] = field(default_factory=list)
    rows: List[List[Any]] = field(default_factory=list)
    row_count: int = 0
    success: bool = True
    error: Optional[str] = None
    # Large data handling fields
    data_file: Optional[str] = None  # Path to parquet file for large results
    data_mode: str = "memory"  # "memory" or "file"

    def to_dicts(self) -> List[Dict[str, Any]]:
        """Convert result to list of dictionaries"""
        return [dict(zip(self.columns, row)) for row in self.rows]


def _get_default_config() -> IoTDBConfig:
    """Get IoTDB config from MetaGPT global configuration"""
    try:
        from metagpt.config2 import Config

        config = Config.default()
        if config.iotdb and config.iotdb.is_configured():
            return config.iotdb
    except Exception:
        pass
    return IoTDBConfig()


class IoTDBClient:
    """IoTDB database client with sync and async SQL execution support"""

    def __init__(self, config: Optional[Union[IoTDBConfig, dict]] = None):
        """
        Initialize IoTDB client

        Args:
            config: IoTDBConfig instance, dict, or None to use global config
        """
        if config is None:
            self.config = _get_default_config()
        elif isinstance(config, dict):
            self.config = IoTDBConfig(**config)
        else:
            self.config = config
        self._session: Optional[Session] = None
        self._executor = ThreadPoolExecutor(max_workers=4)

    @property
    def is_connected(self) -> bool:
        """Check if client is connected"""
        return self._session is not None

    def connect(self) -> bool:
        """Establish connection to IoTDB server"""
        if self._session:
            return True

        if not self.config.is_configured():
            raise ConnectionError("IoTDB is not configured. Please set iotdb config in config2.yaml")

        # Test network connectivity first
        if not self._test_network():
            raise ConnectionError(f"Cannot reach {self.config.host}:{self.config.port}")

        try:
            self._session = Session(
                host=self.config.host,
                port=self.config.port,
                user=self.config.username,
                password=self.config.password,
                fetch_size=self.config.fetch_size,
                zone_id=self.config.zone_id,
            )
            self._session.open(self.config.enable_rpc_compression)

            # Set SQL dialect to TABLE mode
            self._session.execute_non_query_statement("SET SQL_DIALECT=TABLE")

            # Switch to default database
            if self.config.database:
                self._session.execute_non_query_statement(f"USE {self.config.database}")

            return True
        except Exception as e:
            self._session = None
            raise ConnectionError(f"Failed to connect: {e}")

    def disconnect(self):
        """Close connection"""
        if self._session:
            try:
                self._session.close()
            except Exception:
                pass
            finally:
                self._session = None

    def _test_network(self, timeout: int = 5) -> bool:
        """Test network connectivity"""
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(timeout)
            result = sock.connect_ex((self.config.host, self.config.port))
            sock.close()
            return result == 0
        except Exception:
            return False

    def _ensure_connected(self):
        """Ensure connection is established"""
        if not self._session:
            self.connect()

    def _get_field_value(self, field) -> Any:
        """Extract value from IoTDB field with type fallback"""
        for getter in (field.get_string_value, field.get_long_value, field.get_double_value):
            try:
                return getter()
            except Exception:
                continue
        return str(field)

    def _parse_result_set(self, result_set) -> QueryResult:
        """Parse IoTDB result set to QueryResult"""
        result = QueryResult()
        try:
            # Get column names
            result.columns = result_set.get_column_names() or []

            # Get rows (suppress stderr for timezone warnings from IoTDB SDK)
            with _suppress_stderr():
                while result_set.has_next():
                    row = result_set.next()
                    if row:
                        fields = row.get_fields()
                        row_data = [self._get_field_value(f) for f in fields]
                        result.rows.append(row_data)

            result.row_count = len(result.rows)
        except Exception as e:
            result.success = False
            result.error = str(e)

        return result

    def execute_query(self, sql: str, timeout: int = None) -> QueryResult:
        """
        Execute a query SQL statement (SELECT, SHOW, DESCRIBE, etc.)

        Args:
            sql: SQL query statement
            timeout: Query timeout in seconds (default: config.query_timeout)

        Returns:
            QueryResult containing columns and rows
        """
        self._ensure_connected()
        timeout_ms = (timeout or self.config.query_timeout) * 1000

        try:
            with _suppress_stderr():
                result_set = self._session.execute_query_statement(sql, timeout_ms)
            return self._parse_result_set(result_set)
        except Exception as e:
            return QueryResult(success=False, error=str(e))

    def execute_query_count(self, sql: str, timeout: int = None) -> int:
        """
        Execute a COUNT query to estimate row count for the given SQL.

        Args:
            sql: Original SQL query statement
            timeout: Query timeout in seconds (default: config.query_timeout)

        Returns:
            Estimated row count, or -1 if count query fails
        """
        count_sql = f"SELECT COUNT(*) as cnt FROM ({sql})"
        result = self.execute_query(count_sql, timeout)
        if result.success and result.rows:
            try:
                return int(result.rows[0][0])
            except (IndexError, ValueError, TypeError):
                pass
        return -1

    def execute_query_to_file(
        self,
        sql: str,
        output_dir: str = None,
        batch_size: int = None,
        timeout: int = None,
    ) -> QueryResult:
        """
        Execute query and stream results to a Parquet file in batches.
        Suitable for large result sets that don't fit in memory.

        Args:
            sql: SQL query statement
            output_dir: Directory to store result file (default: config.result_output_dir)
            batch_size: Number of rows per batch (default: config.batch_size)
            timeout: Query timeout in seconds (default: config.query_timeout)

        Returns:
            QueryResult with data_file path and data_mode="file"
        """
        self._ensure_connected()
        output_dir = output_dir or self.config.result_output_dir
        batch_size = batch_size or self.config.batch_size
        timeout_ms = (timeout or self.config.query_timeout) * 1000

        # Ensure output directory exists
        Path(output_dir).mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_file = os.path.join(output_dir, f"iotdb_result_{timestamp}_{uuid.uuid4().hex[:8]}.parquet")

        result = QueryResult(data_mode="file", data_file=output_file)
        writer = None
        total_rows = 0

        try:
            with _suppress_stderr():
                result_set = self._session.execute_query_statement(sql, timeout_ms)

            # Get column names
            columns = result_set.get_column_names() or []
            result.columns = columns

            batch_rows = []
            with _suppress_stderr():
                while result_set.has_next():
                    row = result_set.next()
                    if row:
                        fields = row.get_fields()
                        row_data = [self._get_field_value(f) for f in fields]
                        batch_rows.append(row_data)

                    # Write batch when reaching batch_size
                    if len(batch_rows) >= batch_size:
                        writer = self._write_batch_to_parquet(
                            batch_rows, columns, output_file, writer
                        )
                        total_rows += len(batch_rows)
                        batch_rows = []

            # Write remaining rows
            if batch_rows:
                writer = self._write_batch_to_parquet(
                    batch_rows, columns, output_file, writer
                )
                total_rows += len(batch_rows)

            result.row_count = total_rows
            result.success = True

        except Exception as e:
            result.success = False
            result.error = str(e)
            # Clean up partial file on error (ignore cleanup failures)
            try:
                if os.path.exists(output_file):
                    os.remove(output_file)
            except OSError:
                pass
            result.data_file = None

        finally:
            # Close writer safely (ignore close failures to preserve original exception)
            if writer:
                try:
                    writer.close()
                except Exception:
                    pass

        return result

    def _write_batch_to_parquet(
        self,
        rows: List[List[Any]],
        columns: List[str],
        output_file: str,
        writer: Optional[pq.ParquetWriter] = None,
    ) -> pq.ParquetWriter:
        """Write a batch of rows to Parquet file using streaming writer."""
        # Convert rows to column-oriented dict
        data = {col: [row[i] for row in rows] for i, col in enumerate(columns)}
        table = pa.Table.from_pydict(data)

        if writer is None:
            writer = pq.ParquetWriter(output_file, table.schema)

        writer.write_table(table)
        return writer

    async def execute_query_to_file_async(
        self,
        sql: str,
        output_dir: str = None,
        batch_size: int = None,
    ) -> QueryResult:
        """Asynchronously execute query and stream results to file."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            self._executor,
            lambda: self.execute_query_to_file(sql, output_dir, batch_size),
        )

    def execute_non_query(self, sql: str) -> bool:
        """
        Execute a non-query SQL statement (INSERT, DELETE, CREATE, etc.)

        Args:
            sql: SQL statement

        Returns:
            True if successful
        """
        self._ensure_connected()
        try:
            self._session.execute_non_query_statement(sql)
            return True
        except Exception as e:
            raise RuntimeError(f"Execute failed: {e}")

    async def execute_query_async(self, sql: str) -> QueryResult:
        """
        Asynchronously execute a query SQL statement

        Args:
            sql: SQL query statement

        Returns:
            QueryResult containing columns and rows
        """
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self._executor, self.execute_query, sql)

    async def execute_non_query_async(self, sql: str) -> bool:
        """
        Asynchronously execute a non-query SQL statement

        Args:
            sql: SQL statement

        Returns:
            True if successful
        """
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self._executor, self.execute_non_query, sql)

    async def execute_batch_async(self, sql_list: List[str]) -> List[QueryResult]:
        """
        Asynchronously execute multiple SQL queries in parallel

        Args:
            sql_list: List of SQL statements

        Returns:
            List of QueryResult
        """
        tasks = [self.execute_query_async(sql) for sql in sql_list]
        return await asyncio.gather(*tasks)

    def use_database(self, database: str):
        """Switch to specified database"""
        self._ensure_connected()
        self._session.execute_non_query_statement(f"USE {database}")
        self.config.database = database

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.disconnect()

    def __del__(self):
        self.disconnect()
        self._executor.shutdown(wait=False)


@contextmanager
def get_iotdb_client(config: Optional[Union[IoTDBConfig, dict]] = None):
    """Context manager for IoTDB client

    Args:
        config: IoTDBConfig instance, dict, or None to use global config
    """
    client = IoTDBClient(config)
    try:
        client.connect()
        yield client
    finally:
        client.disconnect()
