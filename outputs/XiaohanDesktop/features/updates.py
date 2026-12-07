"""Checks the public release for a newer portable build, downloads it on request and hands over to it."""
import os
import sys
from pathlib import Path

from features import updater

FIRST_CHECK_MS = 15_000
INTERVAL_MS = 6*3600*1000


class UpdateFeature:
    def __init__(self, pet, manifest=None):
        self.pet = pet
        # Only the portable Windows build replaces its own files; source runs and Mac builds never update.
        self.supported = os.name == 'nt' and getattr(sys, 'frozen', False)
        self.install_dir = Path(sys.executable).resolve().parent
        self.source = manifest or updater.MANIFEST_URL
        self.allow_file = manifest is not None
        self.offer = self.check_job = self.install_job = None
        self.status = '还没有检查'
        if self.supported:
            updater.cleanup(self.install_dir)
            pet.root.after(FIRST_CHECK_MS, self.schedule)

    def schedule(self):
        self.request()
        self.pet.root.after(INTERVAL_MS, self.schedule)

    def request(self):
        if not self.supported or not self.pet.state.update_checks or self.check_job or self.install_job:
            return False
        source, allow_file = self.source, self.allow_file
        self.check_job = updater.Job(lambda job: updater.fetch_manifest(source, allow_file))
        self.status = '正在检查更新…'
        return True

    def start(self):
        offer, install_dir = self.offer, self.install_dir
        if offer is None or self.install_job:
            return False

        def work(job):
            return updater.prepare(install_dir, offer, lambda fraction: setattr(job, 'progress', fraction))
        self.install_job = updater.Job(work)
        self.status = f'正在下载 {offer["version"]}…'
        return True

    def text(self):
        if self.install_job:
            return f'正在下载新版本 {round(self.install_job.progress*100)}%'
        if self.offer:
            return f'新版本 {self.offer["version"]} 可以更新'
        return ''

    def poll(self):
        job = self.check_job
        if job and job.done:
            self.check_job = None
            if job.error:
                self.status = '检查更新失败：'+job.error
            elif updater.is_newer(job.result['version']):
                version = job.result['version']
                if self.offer is None or self.offer['version'] != version:
                    self.pet.say(f'小汉有新版本 {version}，在“更多”里点更新', 10)
                self.offer = job.result
                self.status = f'发现新版本 {version}'
            else:
                self.status = '已是最新版本'
        job = self.install_job
        if job and job.done:
            self.install_job = None
            if job.error:
                self.status = '更新失败：'+job.error
                self.pet.say(self.status, 10)
            else:
                self.finish(job.result)

    def finish(self, staged):
        pet = self.pet
        if not pet.begin_close():
            self.status = '已取消更新'
            return
        try:
            updater.launch_installer(staged, self.install_dir, os.getpid())
        except OSError as exc:
            pet.closing = False  # poll runs inside the pet's tick, which keeps scheduling itself.
            self.status = f'没能启动新版本：{exc}'
            pet.say(self.status, 10)
            return
        pet.finish_close()
