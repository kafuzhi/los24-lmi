#!/usr/bin/env python3
"""
用 codeload tar.gz 快照下载 LineageOS 源码（不含 .git 历史），
代替 repo sync，大幅降低磁盘占用。适配 lmi (K30 Pro / POCO F2 Pro)。

来源：基于 gmankab/lineage 的 lineage-download.py（AGPL-3.0）改造，
增加了本地 local_manifests 的合并解析。
"""

import concurrent.futures
import json
import os
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree
from pathlib import Path
from urllib.parse import quote


class config:
    url: str = 'https://codeload.github.com/LineageOS/android/tar.gz/refs/heads/lineage-24.0'
    workdir = Path('workdir')
    manifest: Path = workdir / 'manifests/default.xml'
    # lmi 设备适配：合并进官方 manifest 一起下载
    local_manifests: list[Path] = [Path('local_manifests/lineage24_lmi.xml')]
    source: Path = workdir / 'source'
    # 并发太高会触发 GitHub codeload / googlesource 的 429 限流；默认 5 稳妥
    jobs: int = int(os.environ.get('DOWNLOAD_JOBS', '5'))
    webviews: set[str] = {
        f'LineageOS/android_external_chromium-webview_prebuilt_{arch}'
        for arch in ('arm', 'arm64', 'x86', 'x86_64')
    }


class Projects:
    def __init__(self) -> None:
        # 兜底 github remote：官方 manifest 一般已定义，这里保证 local manifest 可用
        self.remotes: dict[str, xml.etree.ElementTree.Element] = {
            'github': xml.etree.ElementTree.Element('remote', {'name': 'github', 'fetch': '..'})
        }
        self.result: list[xml.etree.ElementTree.Element] = []
        self.default = xml.etree.ElementTree.Element('default', {'remote': 'github', 'revision': 'lineage-24.0'})

    @staticmethod
    def project_path(node: xml.etree.ElementTree.Element) -> str:
        return node.attrib['path']

    def parse_file(self, file: Path) -> None:
        for node in included(file, file.parent):
            if node.tag == 'remote':
                self.remotes[node.attrib['name']] = node
            elif node.tag == 'default':
                self.default = node
            elif node.tag == 'project':
                self.parse_node(node)

    def parse_node(self, node: xml.etree.ElementTree.Element) -> None:
        groups = node.get('groups', '').replace(',', ' ').split()
        if 'notdefault' in groups and 'platform-linux' not in groups:
            return
        remote_name = node.get('remote', self.default.attrib['remote'])
        remote = self.remotes.get(remote_name, self.remotes['github'])
        fetch = remote.attrib['fetch']
        url = f"{'https://github.com' if fetch == '..' else fetch.rstrip('/')}/{node.attrib['name']}"
        revision = node.get('revision') or remote.get('revision') or self.default.attrib['revision']
        node.set('path', node.get('path', node.attrib['name']))
        node.set('url', url)
        node.set('revision', revision)
        # 同 path 去重：local manifest 覆盖官方同名项目
        node_path = node.attrib['path']
        self.result = [n for n in self.result if n.attrib['path'] != node_path]
        self.result.append(node)


class CurlError(Exception):
    def __init__(self, code: str, detail: str = '') -> None:
        self.code = code
        self.detail = detail
        super().__init__(f'HTTP {code} {detail}')


def curl(url: str, *args: str, output: str | Path = '', want_code: bool = False) -> bytes:
    """
    下载器。404 等永久错误快速失败；429/5xx 限流在 Python 层指数退避重试。
    want_code=True 时把 http_code 通过 stderr 最后一行的 '__CODE__xxx' 传回，
    并写入 self.last_code（见 curl.last_code），不污染正常 stdout。
    """
    cmd = [
        'curl', '-q', '-fLsS', '--connect-timeout', '30',
        '--speed-limit', '1024', '--speed-time', '120', '--globoff',
        '--proto', '=https', '--proto-redir', '=https', '--url', url,
    ]
    if not output:
        cmd += ['--max-time', '120']
    else:
        cmd += ['--output', str(output)]
    if want_code:
        # 状态码写到 stderr 尾部，与正常数据分离
        cmd += ['--write-out', '%{stderr}__CODE__%{http_code}']
    cmd += list(args)

    import time
    last_code = '000'
    for attempt in range(8):
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if want_code:
            m = proc.stderr.decode(errors='replace').split('__CODE__')[-1].strip()
            last_code = m if m.isdigit() else '000'
        curl.last_code = last_code
        if proc.returncode == 0:
            return proc.stdout
        # 429 限流 / 5xx 服务错误：退避后重试
        if last_code.startswith('429') or last_code.startswith('5'):
            if attempt < 7:
                wait = min(2 ** attempt, 60)
                print(f'    限流 {last_code}，{wait}s 后重试 ({attempt + 1}/8) {url[:90]}', flush=True)
                time.sleep(wait)
                continue
        # 其他错误（含 404）：交给上层 fallback
        raise CurlError(last_code, proc.stderr.decode(errors='replace'))
    raise CurlError(last_code, 'retry exhausted')


curl.last_code = '000'


def unpack(archive: Path, dest: Path, github: bool = True) -> None:
    dest.mkdir()
    args = ['tar', '-xzf', str(archive), '-C', str(dest), '--no-same-owner']
    if github:
        args.append('--strip-components=1')
    subprocess.run(args, check=True)
    archive.unlink()


def included(file: str | Path, root: Path):
    for node in xml.etree.ElementTree.parse(file).getroot():
        if node.tag == 'include':
            yield from included(root / node.attrib['name'], root)
        else:
            yield node


def lfs(repo: str, dest: Path) -> None:
    """处理 chromium webview 的 git-lfs 大文件指针"""
    file: Path = dest / 'webview.apk'
    pointer = file.read_text().splitlines()
    oid = pointer[1].removeprefix('oid sha256:')
    size = int(pointer[2].removeprefix('size '))
    endpoint = f'https://review.lineageos.org/{repo}.git/info/lfs'
    payload = {'operation': 'download', 'objects': [{'oid': oid, 'size': size}]}
    response = curl(
        endpoint + '/objects/batch',
        '--header', 'Accept: application/vnd.git-lfs+json',
        '--header', 'Content-Type: application/vnd.git-lfs+json',
        '--data-binary', json.dumps(payload),
    )
    batch = json.loads(response)
    action = batch['objects'][0]['actions']['download']
    headers = [arg for k, v in action.get('header', {}).items() for arg in ('--header', f'{k}: {v}')]
    curl(action['href'], *headers, output=file)


def get_commit(url: str, tag: str) -> str:
    peeled = tag + '^{}'
    refs = subprocess.check_output(
        ['git', 'ls-remote', '--exit-code', '--tags', '--', url, tag, peeled],
        text=True, timeout=120,
    )
    commits = {ref: sha for sha, ref in map(str.split, refs.splitlines())}
    return commits.get(peeled) or commits[tag]


def download(node: xml.etree.ElementTree.Element) -> str:
    import time
    name = node.attrib['path']
    url = node.attrib['url']
    revision = node.attrib['revision']
    dest: Path = config.source / name
    if dest.exists():
        return name
    revision = quote(revision, safe='/')
    if url.startswith('https://github.com/'):
        repo = url.removeprefix('https://github.com/')
        archive = f'https://codeload.github.com/{repo}/tar.gz/{revision}'
    else:
        repo = ''
        archive = f'{url}/+archive/{revision}.tar.gz'

    # 下载+解压作为事务，损坏（tar 报错/截断）时整轮重来
    for attempt in range(5):
        with tempfile.TemporaryDirectory(prefix='.tmp-', dir=config.workdir) as tmp:
            tmp = Path(tmp)
            archive_file = tmp / 'archive.tar.gz'
            try:
                curl(archive, output=archive_file, want_code=True)
                # 校验 gzip 完整性，避免损坏文件进入 tar
                subprocess.run(['gzip', '-t', str(archive_file)], check=True,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                unpack(archive=archive_file, dest=tmp / 'source', github=bool(repo))
            except CurlError as exception:
                tag = node.attrib['revision']
                if not repo and tag.startswith('refs/tags/') and exception.code == '404':
                    commit = get_commit(url=url, tag=tag)
                    curl(f'{url}/+archive/{commit}.tar.gz', output=archive_file, want_code=True)
                    unpack(archive=archive_file, dest=tmp / 'source', github=bool(repo))
                else:
                    raise
            except (subprocess.CalledProcessError, OSError) as exception:
                # tar/gzip 失败：通常是限流返回的截断内容，退避后重下
                if attempt < 4:
                    wait = min(2 ** attempt, 30)
                    print(f'    解压失败({type(exception).__name__})，{wait}s 后重下 {name}', flush=True)
                    time.sleep(wait)
                    continue
                raise
            if repo and repo in config.webviews:
                lfs(repo, tmp / 'source')
            dest.parent.mkdir(parents=True, exist_ok=True)
            (tmp / 'source').rename(dest)
            return name
    return name


def place_files(nodes: list[xml.etree.ElementTree.Element]) -> None:
    for tag in ('copyfile', 'linkfile'):
        for node in nodes:
            root: Path = config.source / node.attrib['path']
            for placement in node.findall(tag):
                src = root if placement.attrib['src'] == '.' else root / placement.attrib['src']
                dest: Path = config.source / placement.attrib['dest']
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.unlink(missing_ok=True)
                if tag == 'copyfile':
                    shutil.copy2(src=src, dst=dest)
                    dest.chmod(dest.stat().st_mode & ~0o222)
                else:
                    dest.symlink_to(os.path.relpath(path=src, start=dest.parent))


def main() -> None:
    config.workdir.mkdir(exist_ok=True)
    if not config.manifest.exists():
        archive = config.workdir / 'manifest.tar.gz'
        curl(url=config.url, output=archive)
        unpack(archive=archive, dest=config.workdir / 'manifests')

    projects = Projects()
    projects.parse_file(config.manifest)                       # 官方 lineage-24.0
    for lm in config.local_manifests:                          # lmi 本地适配
        if lm.exists():
            print(f'合并本地 manifest: {lm}', flush=True)
            projects.parse_file(lm)
    nodes = sorted(projects.result, key=Projects.project_path)
    total = len(nodes)
    print(f'共 {total} 个项目待下载', flush=True)

    config.source.mkdir(exist_ok=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=config.jobs) as pool:
        futures = [pool.submit(download, node) for node in nodes]
        for index, future in enumerate(concurrent.futures.as_completed(futures), start=1):
            print(f'[{index}/{total}] {future.result()}', flush=True)

    place_files(nodes)
    print('源码快照下载完成', flush=True)


if __name__ == '__main__':
    main()
