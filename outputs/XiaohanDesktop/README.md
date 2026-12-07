# 小汉桌面宠物

单击桌宠头像，可以在汉堡、图图、小黑和小白之间切换。四位伙伴共有十二种交接动作，各自记住照顾状态。三只猫可以陪你打字，也会回应摸摸。

在「更多 → 设置」开启「汉堡指针 · 整个桌面」，可选 32、48、64 px，大小立即生效。关闭开关或退出小汉，Windows 会恢复原来的指针方案。

本次更新适用于 Windows 64 位桌宠。1.3.0 便携版可以从「更多 → 更新」升级并沿用存档。

首次使用请完整解压 Windows64 ZIP，双击「小汉.exe」。源码环境使用 Python 3.11 和 Pillow，运行本目录的 app.py。

关闭桌宠后可备份整个 data 文件夹。1.3.0 的伙伴进度从汉堡继续；旧版已经解锁的体型按新成长阶段保留。

## 版本与远程更新

当前版本写在 `version.py`。Windows 便携版启动 15 秒后检查一次更新，之后每 6 小时检查一次，从 1.4.1 起优先读取上海 COS 的 `latest.json`，失败时读取公开仓库 `xingtianxiang/xiaohan-desktop` 最新 Release 里的 `latest.json`（版本号、下载地址、SHA-256 和大小）。检查只发出普通的下载请求，不上传任何数据；连不上时不打扰使用，只在设置页记下结果。

发现新版本时提示一次，“更多”首页出现“更新”按钮。点了才下载；下载完核对大小和 SHA-256，解压到程序旁的 `.update` 文件夹，保存进度后退出。随后由新版本替换 `小汉.exe`、`_internal` 等程序文件，`data` 不动，替换失败会恢复旧版并提示，完成后重新打开小汉，新版本启动时删除 `.update`。“更多 → 设置 → 自动检查更新”可以关闭，设置页显示当前版本和上次检查结果。源码运行和 Mac 版不检查更新。

发布新版本：

1. 修改 `version.py` 的版本号，写好 `work/release-notes/<版本>.md`。
2. 按 `work/packaging-requirements.txt` 在 `work/portable-build/venv` 安装依赖，运行 `work/build_portable.py`，安装包输出到 `outputs/releases/<版本>/`。
3. 运行 `work/check_portable.py`，解压后启动两次做检查。
4. 运行 `python work/publish_release.py --prepare-manifest --notes-file work/release-notes/<版本>.md` 生成双源清单。先将带版本号的 ZIP 上传至上海发布桶根目录，设置该对象为公有读私有写。
5. 提交并推送源码，再运行 `python work/publish_release.py --notes-file work/release-notes/<版本>.md`。脚本确认源码已推送、安装包由这份源码构建、版本号没发布过，然后创建 GitHub Release，并以匿名方式下载 `latest.json` 和安装包进行核对。

6. GitHub 发布成功后，将同一份 `latest.json` 上传至上海桶根目录并设为公有读私有写。匿名读取两端清单，核对版本、下载顺序、大小和 SHA-256。

腾讯云和 GitHub 的发布账号均可分发程序更新，请保护两端的写入权限。
