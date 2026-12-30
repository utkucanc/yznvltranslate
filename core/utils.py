import contextlib
import json
import os
import re
import secrets
import time

ATOMIC_TMP_SUFFIX = ".atomic.tmp"
_REPLACE_MAX_ATTEMPTS = 3
_REPLACE_RETRY_DELAY = 0.1  # 100 ms


@contextlib.contextmanager
def atomic_open(path, mode: str = "w", encoding: str = "utf-8"):
    """
    Aynı klasörde `.<ad>.<rastgele>.atomic.tmp` geçici dosyası açar.
    Blok hatasız tamamlanırsa flush + os.fsync + os.replace(tmp, hedef) yapar.
    Windows'ta PermissionError için 100 ms arayla en fazla 3 deneme yapılır.
    İstisna oluşursa geçici dosya silinir, hedef dosyaya dokunulmaz.
    """
    target_path = os.fspath(path)
    parent_dir = os.path.dirname(os.path.abspath(target_path))
    base_name = os.path.basename(target_path)
    if parent_dir:
        os.makedirs(parent_dir, exist_ok=True)

    token = secrets.token_hex(6)
    tmp_path = os.path.join(parent_dir, f".{base_name}.{token}{ATOMIC_TMP_SUFFIX}")

    open_kwargs = {}
    if "b" not in mode:
        open_kwargs["encoding"] = encoding

    f = open(tmp_path, mode, **open_kwargs)  # noqa: SIM115  # Windows'ta os.replace öncesi açıkça flush/fsync/close gerekir; except BaseException ile kapanma ve temizlik garantilidir.
    try:
        yield f
        f.flush()
        os.fsync(f.fileno())
        f.close()
        f = None

        last_err = None
        for attempt in range(_REPLACE_MAX_ATTEMPTS):
            try:
                os.replace(tmp_path, target_path)
                last_err = None
                break
            except PermissionError as exc:
                last_err = exc
                if attempt < _REPLACE_MAX_ATTEMPTS - 1:
                    time.sleep(_REPLACE_RETRY_DELAY)
        if last_err is not None:
            raise last_err
    except BaseException:
        if f is not None and not f.closed:
            try:
                f.close()
            except Exception:  # noqa: S110  # temizlik
                pass
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        raise


def atomic_write_text(path, text: str, encoding: str = "utf-8"):
    """Metni atomik olarak hedef dosyaya yazar."""
    with atomic_open(path, mode="w", encoding=encoding) as f:
        f.write(text)


def atomic_write_json(path, obj, **json_kwargs):
    """JSON nesnesini atomik olarak hedef dosyaya yazar."""
    json_kwargs.setdefault("indent", 4)
    json_kwargs.setdefault("ensure_ascii", False)
    with atomic_open(path, mode="w", encoding="utf-8") as f:
        json.dump(obj, f, **json_kwargs)


def cleanup_stale_atomic_tmp(folder: str, max_age_seconds: float = 86400) -> int:
    """
    Belirtilen klasörde `max_age_seconds` (varsayılan 1 gün) süresinden eski
    `*.atomic.tmp` artık dosyalarını siler.
    """
    if not folder or not os.path.isdir(folder):
        return 0
    now = time.time()
    removed = 0
    for name in os.listdir(folder):
        if not name.endswith(ATOMIC_TMP_SUFFIX):
            continue
        full_path = os.path.join(folder, name)
        if not os.path.isfile(full_path):
            continue
        try:
            age = now - os.path.getmtime(full_path)
            if age > max_age_seconds:
                os.remove(full_path)
                removed += 1
        except OSError:
            pass
    return removed


def format_file_size(size_bytes: int) -> str:
    """Dosya boyutunu okunabilir formata dönüştürür."""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.2f} KB"
    elif size_bytes < 1024 * 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.2f} MB"
    else:
        return f"{size_bytes / (1024 * 1024 * 1024):.2f} GB"

def natural_sort_key(s):
    """Metinleri doğal (insan dostu) sıraya göre sıralamak için bir anahtar döndürür."""
    # Sayıları alfanümerik olarak değil, sayısal olarak sıralar
    return [int(text) if text.isdigit() else text.lower()
            for text in re.split(r'(\d+)', s)]