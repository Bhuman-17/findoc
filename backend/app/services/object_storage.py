"""Private original files, with durable references and explicit tenant context.

R2 references are internal metadata, never public URLs. API authorization precedes
this second owner fence. Local originals remain available during migration.
"""
from __future__ import annotations

from contextlib import contextmanager
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit
import mimetypes
import os
import re
import uuid

from app.core.settings import PROJECT_ROOT, settings
from app.db.scope import PRINCIPAL, SYSTEM
from app.services.performance import timed

MAX_BYTES = 100 * 1024 * 1024
SUFFIXES = {'.pdf', '.csv', '.xlsx', '.xls', '.txt', '.md', '.docx', '.pptx', '.png', '.jpg', '.jpeg', '.webp'}


class StorageUnavailable(RuntimeError):
    """Sanitized boundary error; SDK exceptions can contain signed request data."""


def cloud_disabled():
    return os.environ.get('FINDOC_CLOUD_IO_DISABLED', '').lower() in {'1', 'true'}


def r2_configured():
    return all((settings.r2_bucket_name, settings.r2_endpoint_url,
                settings.r2_access_key_id, settings.r2_secret_access_key))


def r2_enabled():
    return not cloud_disabled() and settings.storage_backend != 'local' and (
        settings.storage_backend == 'r2' or r2_configured())


def is_remote(reference):
    return str(reference).startswith('r2://')


def checksum(path):
    digest = sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def _owner(owner, *, write=False):
    if not owner or (owner == 'demo-public' and write and not SYSTEM.get()):
        raise PermissionError('Storage owner unavailable')
    if not SYSTEM.get() and PRINCIPAL.get() != owner:
        if owner != 'demo-public' or write or not PRINCIPAL.get():
            raise PermissionError('Storage owner mismatch')


def _prefix(owner):
    env = re.sub(r'[^a-zA-Z0-9_-]', '_', settings.app_env)[:32]
    return f'findoc/{env}/owners/{sha256(owner.encode()).hexdigest()}/'


@lru_cache(maxsize=1)
def _client():
    if cloud_disabled() or not r2_configured():
        raise StorageUnavailable('Private object storage is not configured')
    endpoint = urlsplit(settings.r2_endpoint_url)
    if endpoint.scheme != 'https' or endpoint.username or endpoint.password or endpoint.query or endpoint.fragment:
        raise StorageUnavailable('Private object storage requires a valid HTTPS endpoint')
    import boto3
    from botocore.config import Config
    return boto3.client('s3', endpoint_url=settings.r2_endpoint_url,
        aws_access_key_id=settings.r2_access_key_id,
        aws_secret_access_key=settings.r2_secret_access_key, region_name='auto',
        config=Config(signature_version='s3v4', connect_timeout=3, read_timeout=20,
                      retries={'max_attempts': 2, 'mode': 'standard'}, max_pool_connections=8))


def _key(reference, owner, *, write=False):
    _owner(owner, write=write)
    parsed = urlsplit(str(reference))
    key = parsed.path.lstrip('/')
    if parsed.scheme != 'r2' or parsed.netloc != settings.r2_bucket_name or parsed.query or parsed.fragment:
        raise PermissionError('Invalid storage reference')
    if not key.startswith(_prefix(owner)) or '..' in key.split('/') or '%' in key or '\\' in key:
        raise PermissionError('Storage owner mismatch')
    return key


def _safe_local(reference):
    path = Path(reference).resolve()
    # Existing bundled reports/policies, provider filings, and saved uploads.
    roots = [PROJECT_ROOT / name for name in ('storage', 'data')]
    if not any(path.is_relative_to(root.resolve()) for root in roots) or path.suffix.lower() not in SUFFIXES:
        raise PermissionError('Invalid local document reference')
    if not path.is_file():
        raise FileNotFoundError('Stored original is unavailable')
    return path


@timed('object_storage_upload')
def upload(path, owner, *, kind='uploads', on_planned=None):
    """Store a validated new original. Never silently fall back after R2 failure."""
    _owner(owner, write=True)
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in SUFFIXES or not path.is_file() or not 0 < path.stat().st_size <= MAX_BYTES:
        raise ValueError('Unsupported or oversized document')
    expected={'.pdf':b'%PDF','.png':b'\x89PNG','.jpg':b'\xff\xd8\xff','.jpeg':b'\xff\xd8\xff',
              '.docx':b'PK\x03\x04','.xlsx':b'PK\x03\x04','.pptx':b'PK\x03\x04'}.get(suffix)
    if expected:
        with path.open('rb') as stream:
            if not stream.read(12).startswith(expected):raise ValueError('Document content does not match its extension')
    if kind not in {'uploads', 'reports', 'migration', 'diagnostics'}:
        raise ValueError('Unsupported document category')
    digest = checksum(path)
    key = _prefix(owner) + kind + '/' + uuid.uuid4().hex + suffix
    reference = f'r2://{settings.r2_bucket_name}/{key}'
    # Commit a durable recovery intent before the first remote write. Callers
    # handing objects to SQL metadata can recover even if that handoff fails.
    if on_planned is not None:
        on_planned(reference, digest, path.stat().st_size)
    try:
        client = _client()
        with path.open('rb') as stream:
            client.put_object(Bucket=settings.r2_bucket_name, Key=key, Body=stream,
                ContentLength=path.stat().st_size,
                ContentType=mimetypes.guess_type(path.name)[0] or 'application/octet-stream',
                Metadata={'sha256': digest, 'schema': 'findoc-original-v1'})
        head = metadata(reference, owner)
        if head['sha256'] != digest or head['bytes'] != path.stat().st_size:
            raise StorageUnavailable('Original checksum verification failed')
        return reference
    except PermissionError:
        raise
    except Exception:
        raise StorageUnavailable('Private object storage upload failed; local original retained') from None


@timed('object_storage_metadata')
def metadata(reference, owner):
    key = _key(reference, owner)
    try:
        head = _client().head_object(Bucket=settings.r2_bucket_name, Key=key)
        return {'bytes': int(head['ContentLength']), 'sha256': head.get('Metadata', {}).get('sha256'),
                'content_type': head.get('ContentType', 'application/octet-stream')}
    except Exception:
        raise StorageUnavailable('Stored original metadata is unavailable') from None


def exists(reference, owner):
    _owner(owner)
    if not is_remote(reference):
        try:
            return _safe_local(reference).is_file()
        except FileNotFoundError:
            return False
    key = _key(reference, owner)
    try:
        _client().head_object(Bucket=settings.r2_bucket_name, Key=key)
        return True
    except Exception as exc:
        code = getattr(exc, 'response', {}).get('Error', {}).get('Code')
        if str(code) in {'404', 'NoSuchKey', 'NotFound'}:
            return False
        raise StorageUnavailable('Stored original availability could not be verified') from None


@timed('object_storage_download')
def download_temporary(reference, owner):
    """Return a new bounded, checksum-verified local temporary file for API/parser."""
    key = _key(reference, owner)
    suffix = Path(key).suffix.lower()
    if suffix not in SUFFIXES:
        raise PermissionError('Unsupported storage object')
    tmp = NamedTemporaryFile(delete=False, suffix=suffix, prefix='findoc-original-')
    path = Path(tmp.name)
    body = None
    try:
        result = _client().get_object(Bucket=settings.r2_bucket_name, Key=key)
        expected = result.get('Metadata', {}).get('sha256')
        size = int(result.get('ContentLength', MAX_BYTES + 1))
        if not expected or not 0 < size <= MAX_BYTES:
            raise StorageUnavailable('Stored original validation failed')
        body = result['Body']; total = 0; digest = sha256()
        while block := body.read(1024 * 1024):
            total += len(block)
            if total > MAX_BYTES:
                raise StorageUnavailable('Stored original exceeds document limit')
            digest.update(block); tmp.write(block)
        tmp.close()
        if total != size or digest.hexdigest() != expected:
            raise StorageUnavailable('Stored original checksum mismatch')
        return path
    except Exception:
        tmp.close(); path.unlink(missing_ok=True)
        raise StorageUnavailable('Stored original download or verification failed') from None
    finally:
        if body is not None:
            body.close()


@contextmanager
def materialize(reference, owner):
    _owner(owner)
    remote = is_remote(reference)
    path = download_temporary(reference, owner) if remote else _safe_local(reference)
    try:
        yield path
    finally:
        if remote:
            path.unlink(missing_ok=True)


def list_objects(owner, *, limit=100, cursor=None):
    _owner(owner)
    # No bucket-wide listing or raw subject in keys. Pagination stays owner-bound.
    kwargs = dict(Bucket=settings.r2_bucket_name, Prefix=_prefix(owner), MaxKeys=min(max(1, limit), 1000))
    if cursor:
        kwargs['ContinuationToken'] = cursor
    try:
        result = _client().list_objects_v2(**kwargs)
        return {'objects': [{'reference': f'r2://{settings.r2_bucket_name}/{row["Key"]}',
                             'bytes': row['Size'],
                             'last_modified': row['LastModified'].isoformat() if row.get('LastModified') else None}
                            for row in result.get('Contents', [])],
                'cursor': result.get('NextContinuationToken')}
    except Exception:
        raise StorageUnavailable('Private object listing is unavailable') from None


def delete(reference, owner):
    key = _key(reference, owner, write=True)
    try:
        _client().delete_object(Bucket=settings.r2_bucket_name, Key=key)
    except Exception:
        raise StorageUnavailable('Private object deletion is unavailable') from None
