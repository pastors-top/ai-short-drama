# 《山河无主》WP-11：Qwen-Image 本地生图与资产编辑验证包

- 编号：SH-WP-11-QWEN-IMAGE
- 版本：V1.1（验证方案，非实验结果、非生产选型冻结；BF16 各档不在本机验证范围）
- 日期：2026-12-05
- 环境：ComfyUI 3.2；RTX 5060 8GB；系统内存 64GB；NVMe SSD
- 下载策略：ModelScope（魔搭）优先；Comfy-Org 官方 ComfyUI 单文件仓库优先
- 目标：验证 Qwen 图像模型能否成为《山河无主》本地图片资产生产的重要候选

---

## 1. 工作包目标与边界

验证以下能力：
1. 人物定妆、单视角身份参考图。
2. 同一人物不同角度、表情和服装状态的资产编辑。
3. 唐宋之际架空大雍的场景、建筑和天气图。
4. 白幡、纸马、纸人、生活器物、冷兵器等道具图。
5. 可交给 H3 FL2VA / Ref2VA 的分镜首帧。
6. RTX 5060 8GB + 64GB RAM 下的量化、Offload、速度与稳定性。

本工作包只验证图片生成和编辑，不替代 WP-10 视频动作验证，不直接修改正式图片生产流程，不自动替换 Anycook 通道。本文不是实验结果，不表示模型已下载或已运行。

## 2. 技术路线拆分

### QI-A：Qwen-Image-2512 文生图

目标：验证中文复杂提示词、真人写实人物、场景、道具和电影构图。

样本：江砚、老周婆、韩家孝子；韩家大门雪景、灵堂、江家室内；白幡、石狮、纸活、生活器物；分镜首帧。

官方 ComfyUI 模板：
https://github.com/Comfy-Org/workflow_templates/blob/main/templates/image_qwen_Image_2512.json

ModelScope：
- ComfyUI 权重：https://modelscope.cn/models/Comfy-Org/Qwen-Image_ComfyUI
- 原始模型：https://modelscope.cn/models/Qwen/Qwen-Image-2512

### QI-B：Qwen-Image-Edit-2511 图像编辑

目标：在现有角色/场景资产上做局部修改，评估人物身份、构图和未编辑区域保持能力。

样本：
- 江砚身份图：只改指定背景/服装细节，不改变面部身份。
- 老周婆：保留年龄、面部和红花袄，只修指定道具或构图。
- 韩家孝子：哭前/哭后状态分开制作与验收，不能假定编辑能精确还原。
- 韩家大门：修白幡悬挂点、石狮嘴与布幡空间关系。
- 灵堂：修窗纸反光或纸活，不改变整体布局。

官方 ComfyUI 模板：
https://github.com/Comfy-Org/workflow_templates/blob/main/templates/image_qwen_image_edit_2511.json

ModelScope：
- ComfyUI 权重：https://modelscope.cn/models/Comfy-Org/Qwen-Image-Edit_ComfyUI
- 原始模型：https://modelscope.cn/models/Qwen/Qwen-Image-Edit-2511

### QI-C：精度与运行策略对照

量化、采样步数、分辨率和 Offload 是不同变量，必须分开测。

- Qwen-Image-2512 FP8 E4M3FN：首选 ComfyUI 基线。
- Qwen-Image-2512 BF16：**不纳入本机验证**（8GB 显存与 64GB 内存/提交上限不足），不作精度参照。
- Edit-2511 INT8 ConvRot：仅当官方 ModelScope 仓库存在准确文件且当前加载器支持时纳入。
- Edit-2511 FP8mixed：Edit 路线基线，官方 Comfy-Org 仓库在册。
- Edit-2511 BF16：**不纳入本机验证**，不下载、不评估。
- Lightning 4-step LoRA：独立加速对照，不作为质量基线。

注意：DiT FP8 不代表文本编码器也为 FP8。官方模板的 qwen_2.5_vl_7b_fp8_scaled 是独立文本编码器，必须逐组件记录精度。

### QI-D：可选低显存独立路线

若 ComfyUI 原生工作流在 8GB 下无法稳定执行，可另行评估 ModelScope DiffSynth-Studio 的低显存逐层 Offload 路线：
https://github.com/modelscope/DiffSynth-Studio

QI-D 与 ComfyUI 原生路线分开记录，不把一条路线的成功等同于另一条兼容。

## 3. ModelScope 下载规范

### 3.1 来源优先级

1. ComfyUI 单文件权重优先从 Comfy-Org/Qwen-Image_ComfyUI 和 Comfy-Org/Qwen-Image-Edit_ComfyUI 下载。
2. 原始 Diffusers 模型从 Qwen/Qwen-Image-2512、Qwen/Qwen-Image-Edit-2511 获取；不得把 Diffusers 分片当作 ComfyUI 单文件权重。
3. ModelScope 官方仓库缺准确文件时，才检查 Hugging Face 对应官方仓库。
4. 不采用来源不明的个人重打包、合并权重、改名文件或二次量化包作为基线。
5. 下载前检查仓库文件列表、revision、文件大小、许可证及模板依赖。

### 3.2 Qwen-Image-2512 组件

官方 ComfyUI 模板标注：

| 组件 | 文件名 | 参考大小 | 目录 |
|---|---|---:|---|
| DiT | qwen_image_2512_fp8_e4m3fn.safetensors | 19.03 GB | models/diffusion_models |
| Text Encoder | qwen_2.5_vl_7b_fp8_scaled.safetensors | 8.74 GB | models/text_encoders |
| VAE | qwen_image_vae.safetensors | 242 MB | models/vae |
| 可选 LoRA | Qwen-Image-2512-Lightning-4steps-V1.0-fp32.safetensors | 1.58 GB | models/loras |

模板：
https://github.com/Comfy-Org/workflow_templates/blob/main/templates/image_qwen_Image_2512.json

### 3.3 Qwen-Image-Edit-2511 组件

官方 ComfyUI 模板标注：

| 组件 | 文件名 | 参考大小 | 目录 |
|---|---|---:|---|
| DiT | qwen_image_edit_2511_bf16.safetensors | 38.05 GB | models/diffusion_models |
| Text Encoder | qwen_2.5_vl_7b_fp8_scaled.safetensors | 8.74 GB | models/text_encoders |
| VAE | qwen_image_vae.safetensors | 242 MB | models/vae |
| 可选 LoRA | Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors | 810 MB | models/loras |

模板：
https://github.com/Comfy-Org/workflow_templates/blob/main/templates/image_qwen_image_edit_2511.json

文件大小为官方模板标注参考值，下载前须核对 ModelScope 当前仓库。表内 BF16 行只作官方模板口径记录，本机不下载、不验证：64GB 内存无法承载 BF16 DiT 加文本编码器的提交峰值。

### 3.4 下载工具与命令

建议使用独立下载环境，避免污染 ComfyUI、旧 H3 Runtime 和音频环境：

~~~powershell
py -m venv D:\AI\modelscope-venv
D:\AI\modelscope-venv\Scripts\python.exe -m pip install -U pip modelscope
D:\AI\modelscope-venv\Scripts\modelscope.exe download --help
~~~

先确认当前 CLI 是否支持 include 文件筛选，再按仓库准确路径下载 Qwen-Image-2512：

~~~powershell
modelscope download --model Comfy-Org/Qwen-Image_ComfyUI --local_dir "D:\AI\Models\Qwen-Image_ComfyUI" --include "split_files/diffusion_models/qwen_image_2512_fp8_e4m3fn.safetensors" "split_files/text_encoders/qwen_2.5_vl_7b_fp8_scaled.safetensors" "split_files/vae/qwen_image_vae.safetensors"
~~~

Edit-2511 按需下载：

~~~powershell
modelscope download --model Comfy-Org/Qwen-Image-Edit_ComfyUI --local_dir "D:\AI\Models\Qwen-Image-Edit_ComfyUI" --include "split_files/diffusion_models/qwen_image_edit_2511_bf16.safetensors" "split_files/text_encoders/qwen_2.5_vl_7b_fp8_scaled.safetensors" "split_files/vae/qwen_image_vae.safetensors"
~~~

执行前必须核对仓库文件路径和 CLI 参数。若 CLI 不支持 include，查看 download --help，改用当前 SDK 的 snapshot_download(allow_patterns=[...])；不要下载整个仓库。Text Encoder 可能共用，先查本地文件和 SHA-256，避免重复下载。先只下载 QI-A 基线，不要同时下载 BF16、Edit 全套和所有 LoRA。模型权重、令牌和密钥不得提交 GitHub。

## 4. ComfyUI 3.2 环境检查

Owner 已确认本机安装 ComfyUI 3.2。先在 UI 和启动日志中检查，不要求先提供安装目录。

QI-A：
- 官方 Qwen-Image-2512 模板是否加载。
- DiT、Text Encoder、VAE 加载器是否识别模型。
- Turbo 子图是否连接正确 Lightning LoRA 与 4-step 参数。
- 是否有节点导入错误或版本不兼容。

QI-B：
- 官方 Qwen-Image-Edit-2511 模板是否加载。
- 是否存在模板要求的 TextEncodeQwenImageEditPlus 或等价节点。
- 输入图是否正确接入编辑条件。
- 未编辑区域保持约束是否按模板生效。
- 量化加载器是否为当前 ComfyUI 原生支持，不依赖未经审计的第三方节点。

先加载模板，不 Queue。节点缺失时记录 ComfyUI build/commit 和日志，再决定是否更新，不盲目升级。

## 5. RTX 5060 8GB + 64GB RAM 运行策略

Qwen-Image-2512 FP8 DiT 文件约 19GB，Text Encoder 约 8.7GB，远超 8GB 显存。是否能运行取决于当前 ComfyUI 的模型卸载、分块加载、注意力实现、文本编码器卸载和 VAE 解码策略。

| 等级 | 测试 | 目的 | 能否作为生产画质结论 |
|---|---|---|---|
| R0 | 节点/模板加载，不 Queue | 兼容性 | 否 |
| R1 | 低分辨率少步单图 | 冒烟 | 否 |
| R2 | 目标构图标准采样 | 内容方向 | 仅候选 |
| R3 | 目标分辨率、多次复现 | 生产候选 | 进入独立验收后判断 |
| R4 | Edit 复杂多图/高分辨率 | 编辑上限 | 资源实测后判断 |

三层职责：
- GPU：当前执行模块、激活、采样、VAE。
- RAM：CPU Offload、待加载权重、编码、缓存；为 Windows 和 ComfyUI 留余量。
- NVMe：模型、缓存、输入输出；SSD 不是可直接参与 GPU 运算的显存。

监测 GPU 峰值、系统工作集、提交内存、页面文件、CPU、SSD 和单张耗时。持续换页、系统卡死、解码失败或耗时不可接受，即使未 OOM，也判定配置不适合本地生产。

## 6. 《山河无主》时代与视觉约束

世界为架空大雍，视觉基准唐宋之际（约公元 9–10 世纪），制度参考晚唐五代藩镇格局，市井细节可参考北宋。服饰、建筑、地域、道具和军队形制服从项目现有世界观、视觉风格、地域设定、道具服饰与军队视觉文档。

无火器时代：冷兵器为主；火药只用于开山、信号，未形成军械。

允许且仅在剧本有依据时出现：刀、短刀、弯刀、剑、长枪、狼牙棒、钩镰、弓、弩、手弩、箭矢、盾牌、套马索、绳索、札甲、皮甲、山文甲、马队、鼓角、烽火、火把。

禁止：火枪、鸟铳、火绳枪、燧发枪、手铳、火门枪、火炮、炮车、现代枪械、枪械零件、弹壳、弹匣、枪口焰、爆炸弹丸、手榴弹、地雷、现代军装和现代引信。

提示词使用正向时代锚点，不用长串火器负面词刺激模型联想。不得自行给军队添加装备、旗帜、阵形和武器。文字、牌位、旗号、匾额优先后期合成。

视觉要求：真人实拍写实，16:9 横构图；低饱和土色、灰蓝，老周婆大红花袄按角色设定保留；人物年龄、骨相、皮肤细节、服装和发式准确；雪、幡、衣角、烟等风向一致；不出现现代玻璃窗、电线、路灯、车辆、塑料和水泥现代建筑。

## 7. 统一测试样本

从当前已选 E01 同版剧本和已验收资产中选取，不混用旧版 A01–F04。资产未通过验收，先修资产，不用模型输出反向证明输入合格。

| 编号 | 样本 | 输入 | 测试重点 |
|---|---|---|---|
| QI-T01 | 江砚单人定妆/面部近景 | 角色设定 | 年龄、脸型、骨相、皮肤 |
| QI-T02 | 老周婆定妆 | 角色设定 | 58 岁观感、红花袄 |
| QI-T03 | 韩家孝子状态图 | 角色设定 | 哭前/哭后状态区分 |
| QI-T04 | 韩家大门雪景 | 场景设定 | 建筑、白幡、石狮、空间 |
| QI-T05 | 韩家灵堂 | 已验收场景图+修订要求 | 纸活布局、窗纸、空间 |
| QI-T06 | 白幡道具 | 道具文字/参考图 | 布料、悬挂点、自由布边 |
| QI-T07 | 江砚局部编辑 | 现有身份图 | 保留脸部身份 |
| QI-T08 | 老周婆局部编辑 | 现有身份图 | 保留年龄和红花袄 |
| QI-T09 | 同人物角度变化 | 已验收身份图 | 正侧背一致性 |
| QI-T10 | 分镜首帧 | 审核通过的分镜与资产 | 构图、机位、人物/道具位置 |

## 8. 实验矩阵

### 8.1 文生图
- A1：2512 FP8 + FP8 Text Encoder + 标准采样，质量基线。
- A2：同 A1，仅加入 Lightning 4-step LoRA，速度/质量折损对照。
- A3：2512 BF16 —— 本机不验证，取消；不设高精度参照档。

一次只改变采样或 DiT 精度。若权重训练来源或工作流不同，只能作路线对照，不能得出纯量化损失结论。

### 8.2 图像编辑
- B1：Edit-2511 编辑江砚身份图，只修改指定背景。
- B2：Edit-2511 编辑老周婆，只修改指定道具/局部。
- B3：Edit-2511 修订韩家大门白幡悬挂点/空间关系。
- B4：Edit-2511 修订灵堂窗纸或纸活，不改变整体布局。
- B5：同一角色角度/表情变化，检查身份保持。

“人物一致性改善”是模型发布方的能力描述，不等于本项目实测通过。必须检查未要求修改区域是否发生漂移。

### 8.3 运行对照
- FP8 + 标准采样。
- FP8mixed（Edit-2511）标准采样。
- FP8 + Lightning 4 steps。
- Edit-2511 INT8 ConvRot（仅官方文件、官方加载路径确认后）。
- BF16 各档不在本机运行对照内。

记录质量、身份漂移、未编辑区域变化、生成时间、显存/RAM/提交内存/页面文件、OOM 和重试次数。

## 9. 统一验收

每张图片按 1–5 分评分并附缺陷说明：

| 维度 | 权重建议 | 检查 |
|---|---:|---|
| 人物身份与年龄 | 25% | 脸型、五官、年龄、体态、角色特征 |
| 时代与服饰 | 20% | 唐宋形制、发式、衣领、腰带、鞋履、材料 |
| 场景空间 | 15% | 门窗、建筑、人物与道具位置 |
| 构图与摄影 | 15% | 景别、机位、视线、光线、景深 |
| 材质细节 | 10% | 皮肤、麻布、木、石、纸、陶、铁 |
| 中文理解 | 10% | 关键元素、位置、动作与提示词一致 |
| 技术质量 | 5% | 分辨率、伪影、噪点、输出完整性 |

一票否决：角色身份或年龄明显错误；出现火枪、火炮、现代枪械或严重年代错误；核心服装/道具/建筑冲突；明显肢体/面部崩坏；编辑导致身份关键区域明显漂移；文件损坏。

生成成功不等于资产 PASS。按项目 05 验收流程逐张查看；人物脸部锚点以近景图为准，不以缩略图墙代替逐张检查。

## 10. 工作包阶段与闸口

- WP-11.0 环境盘点：记录 ComfyUI build、Python、PyTorch、CUDA、驱动、GPU；加载两个官方模板但不 Queue。
- WP-11.1 本地权重盘点：检查已有模型、Text Encoder、VAE、LoRA；记录大小、SHA-256、来源、许可证；不重复下载。
- WP-11.2 Qwen-Image-2512：只下载缺失的官方 FP8 组件；先单张低风险测试，再测 T01/T02/T04；标准采样先建基线，Lightning 独立对照。
- WP-11.3 Qwen-Image-Edit-2511：先确认 ComfyUI 3.2 模板和加载器；DiT 用官方 fp8mixed；先单张局部编辑，再测身份和场景保持。
- WP-11.4 质量/资源对照：固定输入比较标准采样与 Lightning 4 step；不混不同分辨率和参考图；BF16 不在本机对照内。
- WP-11.5 生产适配评估：若通过，提出接入角色卡、场景卡、道具卡、资产 SHA 清单的方案；不直接替换 Anycook，须经 Owner 决策。

缺日志、图片输出、资源记录和独立验收，不得标记通过。

## 11. 实验归档

~~~text
.temp/model-validation/<日期>/WP-11-QWEN/<路线>/<样本>/<实验编号>/
├── workflow.json
├── workflow_sha256.txt
├── environment.json
├── model_manifest.json
├── input_manifest.json
├── prompt.md
├── parameters.json
├── console.log
├── resource.csv
├── output/
├── contact_sheet/
└── acceptance.md
~~~

记录 ModelScope 仓库 ID、revision/commit（若可得）、文件路径、大小、SHA-256、精度、量化方法、许可证、下载日期和工具版本。权重、令牌和密钥不得提交 GitHub；只提交文档、允许公开的工作流 JSON、哈希、测试记录和验收报告。

## 12. 停止条件

- ComfyUI 3.2 缺少必要节点：记录 build/日志后评估更新，不装来源不明节点。
- ModelScope 文件清单与模板不一致：暂停下载并核对。
- 8GB OOM 或持续换页：记录资源瓶颈，停止极限重试。
- Edit 导致身份关键区域漂移：停止批量编辑，回到定妆/首帧。
- 同一缺陷两轮未改善：停止随机重抽，定位输入、提示词、模型或工作流。
- 不下载任何 BF16 权重（本机不验证 BF16）；不启动云 GPU、不训练、不批量生成。

## 13. 官方参考

- Qwen-Image 项目：https://github.com/QwenLM/Qwen-Image
- Qwen-Image-2512 ComfyUI 模板：https://github.com/Comfy-Org/workflow_templates/blob/main/templates/image_qwen_Image_2512.json
- Qwen-Image-Edit-2511 ComfyUI 模板：https://github.com/Comfy-Org/workflow_templates/blob/main/templates/image_qwen_image_edit_2511.json
- Qwen-Image ComfyUI ModelScope：https://modelscope.cn/models/Comfy-Org/Qwen-Image_ComfyUI
- Qwen-Image-Edit ComfyUI ModelScope：https://modelscope.cn/models/Comfy-Org/Qwen-Image-Edit_ComfyUI
- Qwen-Image-2512 ModelScope：https://modelscope.cn/models/Qwen/Qwen-Image-2512
- Qwen-Image-Edit-2511 ModelScope：https://modelscope.cn/models/Qwen/Qwen-Image-Edit-2511
- DiffSynth-Studio：https://github.com/modelscope/DiffSynth-Studio

本文定义 WP-11 验证方案，不是模型实测结果或生产选型冻结。
