<div align="center">

# 🎮 GameSkills

**面向游戏开发实战的 Agent Skills 工具库（持续更新）**

<p>
  <a href="./README.md"><img src="https://img.shields.io/badge/Language-English-6e7781?style=for-the-badge" alt="Switch to English" /></a>
  <a href="./README_CN.md"><img src="https://img.shields.io/badge/%E8%AF%AD%E8%A8%80-%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-0969da?style=for-the-badge" alt="简体中文（当前）" /></a>
</p>

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](./LICENSE)
[![Author: shiliyu](https://img.shields.io/badge/Author-shiliyu-orange.svg)](https://github.com/shiliyu1991-lang)
[![Release](https://img.shields.io/github/v/release/shiliyu1991-lang/gameskills?color=blue)](https://github.com/shiliyu1991-lang/gameskills/releases)
[![Agent Skills Standard](https://img.shields.io/badge/Standard-Agent%20Skills%20(SKILL.md)-informational.svg)](#%EF%B8%8F-仓库目录规范便于后续持续新增-skill)

</div>

---

## 项目简介

`GameSkills` 是一个遵循开放 **Agent Skills（`SKILL.md`）** 规范的开源技能仓库，用于沉淀真实游戏开发项目中的工程化 SOP、Prompt 模板与自动化脚本。  
适用于 **Antigravity、Claude Code、Cursor、Gemini CLI、Codex** 等主流 AI 编码 Agent。本仓库会持续补充游戏开发各环节的实用 Skill（美术管线、数值仿真、音频合成、上架物料、分包审计等）。

---

## 📦 技能目录（Skills Catalog）

| Skill 名称 | 目录 | 核心用途 | 推荐 AI 模型 / 能力要求 | 状态 |
| :--- | :--- | :--- | :--- | :--- |
| **`2d-game-art-pipeline`** | [`skills/2d-game-art-pipeline`](./skills/2d-game-art-pipeline) | 2D 游戏端到端 AI 美术生产管线：画风锁定拼板生图、白底去白晕 / 黑底发光 VFX 透明提取、多策略拆图对齐、无缝地图处理、Shelf/Skyline 256 色图集打包、保 UUID 无损热补丁 | **编排/质检**：多模态强工具模型（Gemini Pro / Claude Sonnet·Opus / GPT-5）<br>**生图**：Gemini 原生生图 / GPT Image | ✅ 已发布 |

> 更多游戏开发 Skill 规划中，欢迎 Star / Watch 跟踪后续更新。

---

## 🔧 技能详解

### 1. `2d-game-art-pipeline`（2D 游戏 AI 自动化美术管线）

#### 用途
将 AI 生成的拼板原图一键转化为可直接进引擎（Cocos Creator / Godot / Unity 2D / Phaser 等）、合批友好、体积可控的 2D 游戏成品美术资源，覆盖从出图到热更新的完整闭环：
- **画风锁定与拼板 Prompt 规范**：内置风格锚点、3 帧行走循环（`0-1-0-2`）、4 帧灵宠/飞行循环、纯黑底 2×2 发光 VFX、水平 `+X` 武器弹幕、九宫格无字 UI、无缝地表、16:9 剧情图模板及小游戏审核避坑规则（[`references/prompt-templates.md`](./skills/2d-game-art-pipeline/references/prompt-templates.md)）。
- **双通道高精度抠图**：
  - 白底精灵：四边泛洪去背 + 1px 抗锯齿去白晕压暗 + 按需选择性内部去白洞（防挖穿白毛/白袍）。
  - 黑底发光特效：`black_to_alpha` 亮度转 Alpha + Gamma 提亮外晕 + RGB 反预乘，兼容普通混合与叠加混合。
- **多策略拆图与规范对齐**：支持连通域行优先（`components`）、稀疏列投影（`columns`，专治浮空剑/分离光效）、固定网格（`grid`）、邻帧残片剥离（`isolate`）、脚步底对齐、飞剑剑身中轴对齐、掉落物描边外发光与无缝地图交叉淡化降饱和。
- **图集装箱与保 UUID 无损热补丁**：Shelf 与 Skyline 双算法择优装箱 + 256 色带透明索引 PNG（体积直降约 3×）；支持**原地覆写既有 Rect** 与**碰撞校验空隙塞帧 + 确定性 `uuid5` 写回 `.plist.meta`**，不破坏引擎既有引用（[`references/atlas-patching.md`](./skills/2d-game-art-pipeline/references/atlas-patching.md)）。
- **自带通用可执行脚本**：[`scripts/art_kit.py`](./skills/2d-game-art-pipeline/scripts/art_kit.py)（全功能 CLI + Python 库）与 [`scripts/img_receiver.py`](./skills/2d-game-art-pipeline/scripts/img_receiver.py)（网页端 CSP 绕过本地中继收图）。

#### 适合哪些 AI 模型？
该 Skill 包含**“脚本编排 + 预览图肉眼质检”**与**“AI 生图”**两层任务，推荐搭配如下：

| 角色 | 推荐模型 | 原因与要求 |
| :--- | :--- | :--- |
| **Agent 编排 & 视觉 QA 模型**（读取 Skill、调用工具脚本、检查标注预览图） | • **Gemini 2.5 Pro / Gemini 3 / Gemini 4 系列**<br>• **Claude Sonnet 4 / Opus 4 系列**<br>• **GPT-5 / Codex 多模态系列** | **强依赖两项能力**：① 稳定的终端/Python 工具调用；② **多模态看图能力**（必须能直接读预览拼图识别白边、切错、穿帮与画风漂移）。不建议用纯文本无视觉模型或小参数弱工具模型。 |
| **图像生成模型**（产出 Sprite Sheet 原图） | • **Gemini 原生生图**（长对话风格锚定 / Imagen）<br>• **GPT Image**（`gpt-image-1` / 4o Image） | 对“纯白底/纯黑底、无文字、2×2/1×3 干净排版、严格参考基准图画风”的指令遵循度最高。Python 切图与打包脚本完全独立，不绑定特定生图模型。 |

#### 安装方式

任选其一即可：

1. **使用 CLI 一键安装（支持多 Agent）**：
   ```bash
   npx skills add shiliyu1991-lang/gameskills --skill 2d-game-art-pipeline
   ```
2. **手动拷贝到对应 Agent 技能目录**：
   ```bash
   git clone https://github.com/shiliyu1991-lang/gameskills.git
   ```
   将 `skills/2d-game-art-pipeline` 拷贝到以下任意位置：
   - **Antigravity**：全局 `~/.gemini/config/skills/` 或项目内 `.agents/skills/`
   - **Claude Code**：全局 `~/.claude/skills/` 或项目内 `.claude/skills/`
   - **Cursor / Codex / Gemini CLI**：项目内 `.agents/skills/`

3. **安装脚本 Python 依赖**：
   ```bash
   pip install pillow numpy
   # 可选：安装 scipy 可加速连通域与孤立噪点处理（不装也会自动回退纯 Python 实现）
   pip install scipy
   ```

#### 用法示例

**方式 A：在 AI Agent 对话中直接触发**  
安装好后无需背命令，直接自然语言描述需求，Agent 会自动按需激活 Skill：
- “帮我按水墨画风生成一组 3 帧怪物行走图，白底抠图底对齐，打包进 `mon_ch2` 图集并生成预览图验收。”
- “给这张纯黑底 2×2 技能特效图做透明提取，先扫描 `battle.png` 的空闲区域，再无损塞帧更新 `.plist` 和 `.plist.meta`，别破坏原有 UUID。”
- “把这张地面图做成 1024×1024 无缝平铺地图，并适当降饱和压暗突出前景战斗。”

**方式 B：直接命令行调用内置工具 `art_kit.py`**
```bash
# 1. 白底 3 帧行走图抠图 + 连通域拆图 + 底对齐 + 描边 + 导出 QA 预览图
python skills/2d-game-art-pipeline/scripts/art_kit.py cut raw_mon.png out_frames/ mon_0,mon_1,mon_2 \
  --bg white --mode components --align bottom --size 128 --preview qa_mon.jpg

# 2. 纯黑底 2x2 发光 VFX 提取透明通道
python skills/2d-game-art-pipeline/scripts/art_kit.py cut raw_vfx.png out_vfx/ fx_1,fx_2,fx_3,fx_4 \
  --bg black --mode grid --grid 2x2 --size 160 --preview qa_vfx.jpg

# 3. 地面无缝平铺 + 降饱和压暗
python skills/2d-game-art-pipeline/scripts/art_kit.py seamless raw_map.png map_ch1.jpg \
  --size 1024 --sat 0.72 --bri 0.85

# 4. Shelf vs Skyline 择优打包图集 + 256 色压包 + 标注预览图
python skills/2d-game-art-pipeline/scripts/art_kit.py pack out_frames/ dist_atlas/ battle \
  --widths 1024,2048 --preview atlas_preview.jpg

# 5. 原地无损替换既有帧（不动 .plist 坐标与 .meta UUID；飞剑支持 --align blade 剑身中轴对齐）
python skills/2d-game-art-pipeline/scripts/art_kit.py patch-inplace battle.png battle.plist fx_sword new_sword.png \
  --align blade

# 6. 扫描图集空闲区并碰撞校验无损塞入新帧（可选同步更新 Cocos 2.x .plist.meta）
python skills/2d-game-art-pipeline/scripts/art_kit.py find-gaps battle.png battle.plist --min-w 96 --min-h 96
python skills/2d-game-art-pipeline/scripts/art_kit.py patch-insert battle.png battle.plist fx_new out_vfx/fx_1.png \
  --x 650 --y 1748 --w 128 --h 128 --meta battle.plist.meta --preview atlas_patched.jpg

# 7. 启动本地中继服务接收网页端 AI 导出的原图（绕过 CSP）
python skills/2d-game-art-pipeline/scripts/img_receiver.py --out art_raw --port 8765
```

---

## 🗂️ 仓库目录规范（便于后续持续新增 Skill）

```text
gameskills/
├── README.md                        # 英文主说明页（默认首页）
├── README_CN.md                     # 简体中文说明页
├── CITATION.cff                     # 标准引用元数据（GitHub Cite 按钮）
├── LICENSE                          # MIT 开源协议（Copyright shiliyu）
└── skills/
    └── <skill-name>/
        ├── SKILL.md                 # 必填：YAML frontmatter（含作者与版本元数据）+ 精炼 SOP
        ├── references/              # 可选：按需加载的详细规范与模板
        └── scripts/                 # 可选：通用可执行辅助脚本
```

---

## 👤 作者与署名说明

- **原创作者**：**shiliyu**（[@shiliyu1991-lang](https://github.com/shiliyu1991-lang)）
- **开源协议**：[MIT License](./LICENSE) — 欢迎自由使用、修改与再分发，但请保留原作者 `shiliyu` 的版权声明与本仓库出处（`https://github.com/shiliyu1991-lang/gameskills`）。
- **引用方式**：可点击 GitHub 右侧栏 **“Cite this repository”**（由 [`CITATION.cff`](./CITATION.cff) 生成）一键复制规范引用。
