#!/usr/bin/env python3
"""Import a validated GTFS ZIP into an isolated local B-ROUTE SQLite database.

This uses the real streaming Worker validator and batch importer but never
connects to COS or PostgreSQL. It is for local testing only.
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import shutil
import sqlite3
import sys
import types
import uuid
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path


def install_minimal_web_dependency_stubs() -> bool:
    """Provide import-only stubs for web packages not needed by the GTFS Worker.

    The real API/Worker data and database functions remain in use. Only FastAPI,
    Pydantic, httpx and dotenv imports are stubbed; this mode is for isolated
    local imports and must never be used to serve the web application.
    """
    force = os.getenv("BROUTE_FORCE_MINIMAL_WEB_DEPS", "").strip() == "1"
    missing = []
    for name in ("fastapi", "pydantic", "httpx", "dotenv"):
        try:
            if importlib.util.find_spec(name) is None:
                missing.append(name)
        except (ImportError, ValueError):
            missing.append(name)
    if not force and not missing:
        return False

    def parameter_default(*args, **kwargs):
        if "default_factory" in kwargs:
            return kwargs["default_factory"]()
        if "default" in kwargs:
            return kwargs["default"]
        return args[0] if args else None

    class HTTPException(Exception):
        def __init__(self, status_code=500, detail=None, headers=None):
            super().__init__(detail)
            self.status_code = status_code
            self.detail = detail
            self.headers = headers

    class FastAPI:
        def __init__(self, *args, **kwargs):
            self.title = kwargs.get("title", "")

        def add_middleware(self, *args, **kwargs):
            return None

        def __getattr__(self, _name):
            def decorator(*args, **kwargs):
                def register(function):
                    return function
                if len(args) == 1 and callable(args[0]) and not kwargs:
                    return args[0]
                return register
            return decorator

    class BaseModel:
        pass

    class Request:
        pass

    class Response:
        pass

    class UploadFile:
        pass

    class RedirectResponse:
        pass

    fastapi = types.ModuleType("fastapi")
    fastapi.__path__ = []
    fastapi.FastAPI = FastAPI
    fastapi.HTTPException = HTTPException
    fastapi.File = parameter_default
    fastapi.Form = parameter_default
    fastapi.Header = parameter_default
    fastapi.Query = parameter_default
    fastapi.Request = Request
    fastapi.Response = Response
    fastapi.UploadFile = UploadFile

    middleware = types.ModuleType("fastapi.middleware")
    middleware.__path__ = []
    cors = types.ModuleType("fastapi.middleware.cors")
    cors.CORSMiddleware = type("CORSMiddleware", (), {})
    responses = types.ModuleType("fastapi.responses")
    responses.RedirectResponse = RedirectResponse

    pydantic = types.ModuleType("pydantic")
    pydantic.BaseModel = BaseModel
    pydantic.Field = parameter_default

    httpx = types.ModuleType("httpx")
    dotenv = types.ModuleType("dotenv")
    dotenv.load_dotenv = lambda *args, **kwargs: False

    sys.modules.update({
        "fastapi": fastapi,
        "fastapi.middleware": middleware,
        "fastapi.middleware.cors": cors,
        "fastapi.responses": responses,
        "pydantic": pydantic,
        "httpx": httpx,
        "dotenv": dotenv,
    })
    return True


def install_local_timezone_fallback() -> bool:
    """Use fixed KST only for local Android imports when IANA tzfiles are absent.

    Android stores timezone rules in its own packed database, which Python's
    zoneinfo does not read as a directory of TZif files. B-ROUTE currently
    supports Korea Standard Time (UTC+09:00) for this local test feed.
    """
    import zoneinfo

    force = os.getenv("BROUTE_FORCE_KST_TIMEZONE_FALLBACK", "").strip() == "1"
    if not force:
        try:
            zoneinfo.ZoneInfo("Asia/Seoul")
            return False
        except zoneinfo.ZoneInfoNotFoundError:
            pass

    original_zone_info = zoneinfo.ZoneInfo

    def compatible_zone_info(key: str, *args, **kwargs):
        if key == "Asia/Seoul" and not args and not kwargs:
            return timezone(timedelta(hours=9), name="Asia/Seoul")
        return original_zone_info(key, *args, **kwargs)

    # This patch exists only in this local-import process. It does not modify
    # the deployed API or alter any non-Korean timezone.
    zoneinfo.ZoneInfo = compatible_zone_info
    return True


def load_worker(project_root: Path, database_path: Path):
    used_timezone_fallback = install_local_timezone_fallback()
    if used_timezone_fallback:
        print("Android/Termux에 IANA 시간대 파일이 없어 로컬 시험에 KST(UTC+09:00) 사용", flush=True)
    os.environ.update({
        "APP_ENV": "development",
        "DATABASE_URL": "",
        "DATABASE_PATH": str(database_path.resolve()),
        "DATA_DIR": str(database_path.parent.resolve()),
        "APP_TIMEZONE": "Asia/Seoul",
        "GTFS_WORKER_BATCH_ROWS": "20000",
        "GTFS_WORKER_ID": "local-gtfs-test",
    })
    used_stubs = install_minimal_web_dependency_stubs()
    if used_stubs:
        print("웹 프레임워크 의존성 없음: 로컬 가져오기 전용 경량 호환 모드 사용", flush=True)
    worker_path = project_root / "workers" / "gtfs_import_worker.py"
    spec = importlib.util.spec_from_file_location("broute_local_gtfs_worker", worker_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Worker 파일을 열 수 없습니다: {worker_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def main() -> int:
    parser = argparse.ArgumentParser(description="B-ROUTE local SQLite GTFS test importer")
    parser.add_argument("--zip", required=True, type=Path, help="검증된 GTFS ZIP")
    parser.add_argument("--db", required=True, type=Path, help="새로 만들 SQLite DB 경로")
    args = parser.parse_args()

    archive = args.zip.expanduser().resolve()
    db_path = args.db.expanduser().resolve()
    project_root = Path(__file__).resolve().parents[1]

    if not archive.is_file():
        print(f"GTFS ZIP 파일이 없습니다: {archive}", file=sys.stderr)
        return 2
    if db_path.exists():
        print(f"기존 파일을 덮어쓰지 않도록 중단했습니다: {db_path}", file=sys.stderr)
        print("새로운 DB 파일명을 지정해 주세요.", file=sys.stderr)
        return 2
    db_path.parent.mkdir(parents=True, exist_ok=True)

    free = shutil.disk_usage(db_path.parent).free
    if free < 1024**3:
        print(f"남은 저장 공간이 1GB 미만입니다: {free:,} bytes", file=sys.stderr)
        print("공간을 확보한 뒤 다시 실행해 주세요.", file=sys.stderr)
        return 2

    worker = None
    try:
        worker = load_worker(project_root, db_path)
        api = worker.api
        api.init_db()

        validation = worker.validate_archive_streaming(archive)
        checksum = worker.sha256_file(archive)
        source_id = "local-ktdb-" + uuid.uuid4().hex[:12]
        job_id = "local-job-" + uuid.uuid4().hex[:12]
        feed_id = "local-feed-" + uuid.uuid4().hex[:12]
        now = worker.now_iso()
        file_size = archive.stat().st_size
        file_name = archive.name

        # Register a clearly marked local-only source. Reuse/licensing terms
        # have not been confirmed, so this database must not be published.
        with closing(api.db()) as con:
            con.execute(
                "INSERT INTO data_sources(source_id,name,provider,dataset_type,transport_modes_json,country,region,source_url,license_name,update_frequency,notes,active,created_by,created_at,updated_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (source_id, "KTDB 부산권 로컬 시험 데이터", "KTDB", "gtfs_static",
                 '["bus","rail"]', "KR", "부산권 시험 범위", "",
                 "미확인 - 로컬 시험 전용", "manual",
                 "2025년 3월 기준 데이터 / 2026-10-27 개정본. 이용허락 미확인. 공개·재배포 금지.",
                 1, "local-test", now, now)
            )
            con.execute(
                "INSERT INTO gtfs_staging_uploads(job_id,source_id,file_name,expected_size,object_key,cos_upload_id,source_version,effective_date,expected_sha256,actual_sha256,status,progress_percent,progress_phase,processed_rows,created_by,created_at,updated_at,completed_at,feed_id,release_id,error_message) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (job_id, source_id, file_name, file_size, "local-test/" + job_id, "",
                 "KTDB-2025-03-revision-2026-10-27", "", checksum, checksum,
                 "processing", 1, "local_validate", 0, "local-test", now, now,
                 None, feed_id, "", "")
            )
            con.commit()

        job = {
            "job_id": job_id,
            "source_id": source_id,
            "file_name": file_name,
            "expected_size": file_size,
            "object_key": "local-test/" + job_id,
            "source_version": "KTDB-2025-03-revision-2026-10-27",
            "effective_date": "",
            "expected_sha256": checksum,
            "feed_id": feed_id,
            "created_by": "local-test",
        }

        result = worker.import_archive_in_batches(archive, job, checksum, validation)

        with closing(api.db()) as con:
            actual = {
                table: con.execute(f"SELECT COUNT(*) FROM {table} WHERE feed_id=?", (feed_id,)).fetchone()[0]
                for table in ("stops", "routes", "trips", "stop_times", "gtfs_transfers", "calendars")
            }
            feed = con.execute("SELECT agency,is_active FROM feeds WHERE feed_id=?", (feed_id,)).fetchone()
            job_row = con.execute("SELECT status,progress_phase FROM gtfs_staging_uploads WHERE job_id=?", (job_id,)).fetchone()
            con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            con.commit()

        print("===== B-ROUTE 로컬 SQLite 가져오기 성공 =====")
        print("DB 경로:", db_path)
        print("가져오기 결과:", result)
        print("실제 DB 행 수:")
        for name, count in actual.items():
            print(f"  {name}: {count}")
        print("기관:", feed["agency"] if feed else "확인 실패")
        print("로컬 Feed 활성화:", bool(feed["is_active"]) if feed else False)
        print("작업 상태:", job_row["status"] if job_row else "확인 실패")
        print(f"DB 파일 크기: {db_path.stat().st_size:,} bytes")
        print(f"남은 저장 공간: {shutil.disk_usage(db_path.parent).free:,} bytes")
        print("주의: 이 DB는 휴대폰 내부 시험용이며 Render 운영 DB에는 업로드되지 않았습니다.")
        print("주의: KTDB 시간표 기준일 및 재사용 권한은 별도로 확인해야 합니다.")
        return 0
    except Exception as exc:
        print(f"로컬 가져오기 실패: {type(exc).__name__}: {exc}", file=sys.stderr)
        if db_path.exists():
            print(f"부분 시험 DB가 남아 있을 수 있습니다: {db_path}", file=sys.stderr)
            print("이 파일은 운영 DB가 아니며, 상태 확인 전에는 삭제하지 마세요.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
