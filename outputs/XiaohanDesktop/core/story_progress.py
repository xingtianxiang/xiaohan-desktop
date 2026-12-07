"""Shared story.xml v1. The pet save and the story profile have separate lifetimes."""
import errno
import logging
import os
import re
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

ALL_CHAPTERS = 511
NAMED = 15  # C0 through C3
MEMORIES = (1 << 7) - 1  # C0 through C6: the memory chapters, which Burger has to see through before growing big
active_story = ContextVar('active_story', default=None)


@dataclass(frozen=True)
class StoryProgress:
    chapters: int = 0
    growth: str = 'small'
    legacy: bool = False
    gates: bool = False

    @property
    def memories_done(self):
        """Whether the story lets Burger grow big: always while the gates are off."""
        return not self.gates or self.chapters & MEMORIES == MEMORIES

    def today_open(self, chapter):
        if chapter not in (7, 8):
            raise ValueError('今天篇只有 C7 和 C8')
        required = (1 << chapter) - 1
        return not self.gates or (self.growth == 'large' and self.chapters & required == required)


class StoryStore:
    def __init__(self, directory=None, mac=None):
        self.mac = sys.platform == 'darwin' if mac is None else mac
        if directory is None:
            directory = os.environ.get('XIAOHAN_STORY_DIR')
        if directory is None:
            if self.mac:
                directory = Path.home() / 'Library/Application Support/XiaohanDesktop'
            else:
                directory = Path(os.environ['LOCALAPPDATA']) / 'XiaohanTown'
        if not Path(directory).is_absolute():
            raise ValueError('主线目录需要绝对路径')
        self.path = Path(directory) / 'story.xml'

    @contextmanager
    def _locked(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.with_suffix('.lock').open('a+b') as lock:
            if os.name == 'nt':
                import msvcrt
                lock.seek(0)
                deadline = time.monotonic() + 3
                while True:
                    try:
                        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                        break
                    except OSError as exc:
                        if exc.errno not in (errno.EACCES, errno.EDEADLK) or time.monotonic() >= deadline:
                            raise
                        time.sleep(.02)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX)
            yield  # Closing the handle also releases the lock on errors.

    def _read(self):
        try:
            raw = self.path.read_bytes()
        except FileNotFoundError:
            return None
        try:
            if b'<!' in raw:
                raise ValueError('主线 XML 不接受声明节点')
            root = ET.fromstring(raw.decode('utf-8-sig'))
        except (ET.ParseError, UnicodeError) as exc:
            raise ValueError('主线 XML 无法读取') from exc
        f = root.attrib
        if (root.tag != 'story' or len(root) or (root.text or '').strip()
                or f.keys() != {'version', 'chapters', 'growth', 'gates', 'legacy'}
                or f['version'] != '1' or not re.fullmatch(r'[0-9]{1,3}', f['chapters'])
                or f['growth'] not in ('small', 'large')
                or any(f[k] not in ('0', '1') for k in ('legacy', 'gates'))):
            raise ValueError('主线字段或版本无效')
        mask = int(f['chapters'])
        legacy = f['legacy'] == '1'
        if mask > ALL_CHAPTERS or legacy and mask & NAMED != NAMED:
            raise ValueError('主线章节记录无效')
        return StoryProgress(mask, f['growth'], legacy, f['gates'] == '1')

    def read(self):
        with self._locked():
            return self._read() or StoryProgress()

    def sync(self, *, adult=False, legacy=False, chapter=None):
        if chapter is not None and (type(chapter) is not int or not 0 <= chapter <= 8):
            raise ValueError('章号须为 C0～C8')
        with self._locked():
            original = self._read()
            prior = original or StoryProgress()
            mask = prior.chapters
            if chapter is not None:
                mask |= 1 << chapter
            if legacy:
                mask |= NAMED
            current = StoryProgress(ALL_CHAPTERS if self.mac else mask,
                                    'large' if adult else prior.growth,
                                    prior.legacy or legacy or self.mac, prior.gates)
            if original != current:
                node = ET.Element('story', version='1', chapters=str(current.chapters),
                                  growth=current.growth, legacy=str(int(current.legacy)),
                                  gates=str(int(current.gates)))
                fd, name = tempfile.mkstemp(dir=self.path.parent, prefix='story-')
                try:
                    with os.fdopen(fd, 'wb') as f:
                        ET.ElementTree(node).write(f, encoding='utf-8')
                        f.flush()
                        os.fsync(f.fileno())
                    os.replace(name, self.path)
                finally:
                    Path(name).unlink(missing_ok=True)
            return current


def memories_done():
    """Whether the story lets Burger grow big. Mac has no client and plays as if every chapter were done; an
    unreadable story file does not hold her growth back, as the pet save keeps working when the story cannot."""
    store = active_story.get()
    if store is None or store.mac:
        return True
    try:
        return store.read().memories_done
    except (OSError, ValueError) as exc:
        logging.getLogger(__name__).warning('主线读取未完成：%s', exc)
        return True


def publish_pet(state, adult_stage):
    store = active_story.get()
    if store is None:
        return
    try:
        current = store.sync(adult=state.unlocked_stage >= adult_stage, legacy=not state.story_imported)
    except (OSError, ValueError) as exc:
        logging.getLogger(__name__).warning('主线同步未完成：%s', exc)
    else:
        state.story_imported = True
        state._memories_done = store.mac or current.memories_done
