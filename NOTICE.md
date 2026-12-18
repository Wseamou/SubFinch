# 组件与资料来源

项目自有程序使用 MIT 许可。第三方组件保留各自的版权和许可；项目与 FURIA、Valve、Google、YouTube、哔哩哔哩无官方关联。此包不附带视频、队标或任何素材转载授权。

- 字体：[Noto Sans CJK SC Medium](https://github.com/notofonts/noto-cjk)，Copyright 2014–2021 Adobe；Noto 是 Google Inc. 的商标。字体原件及 SIL Open Font License 见 app/fonts/。
- 构建时获取 [biliup-cli 1.3.8](https://github.com/biliup/biliup/releases/tag/v1.3.8)、[Deno 2.9.9](https://github.com/denoland/deno/releases/tag/v2.9.9)、[Whisper small](https://huggingface.co/Systran/faster-whisper-small) 的 CTranslate2 转换版。见 fetch.py 的固定版本和校验值、licenses/ 内许可及镜像内 /opt/tools/THIRD-PARTY-NOTICES.txt。
- 运行依赖来自 [Python](https://www.python.org/)、[yt-dlp](https://github.com/yt-dlp/yt-dlp)、[faster-whisper](https://github.com/SYSTRAN/faster-whisper)、[CTranslate2](https://github.com/OpenNMT/CTranslate2)、[Debian FFmpeg](https://packages.debian.org/bookworm/ffmpeg)。镜像内 Debian 组件的版权信息见 /usr/share/doc/*/copyright，Python 包见 site-packages 的发行元数据。分发镜像时请核对第三方组件的再分发、对应源代码及声明要求；发布自有项目建议提供源码构建包。
- CS2 术语按语境整理，并非官方译名。报点参考 [CS2Util](https://www.cs2util.com/pt/callouts)、[巴葡社区指南](https://steamcommunity.com/sharedfiles/filedetails/?id=3560007190)；公开电竞 ID 与真实姓名资料参考 [HLTV](https://www.hltv.org/)、[Liquipedia](https://liquipedia.net/counterstrike/FURIA)、[Strikle](https://strikle.app/players) 和 [IEM Cologne Major 2026](https://en.wikipedia.org/wiki/IEM_Cologne_Major_2026)。姓名是选手、教练公开资料，不是用户账号。未提供私人通讯录或个人账户配置。
