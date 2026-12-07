# WP-11 Qwen-Image 本地生图与资产编辑验证报告（两轮全量）

- 编号：WP-11-VERIFY-REPORT
- 范围：QI-A 文生图（2512 FP8）+ QI-B 图像编辑（Edit-2511 fp8mixed）
- 依据：`.doc/小说/山河无主/.流程/WP-11-Qwen-Image本地生图与资产编辑验证包.md` V1.1 —— §5 / §6 / §7 / §8.1 / §8.2 / §8.3 / §9 / §10 / §11 / §12
- 归档根：`.temp/model-validation/20261205/WP-11-QWEN/`
- 独立验收：`verify/AUDIT-QI-A.md`（首轮 BLOCKED）→ `verify/AUDIT-QI-A-RECHECK.md`（复验 PASS 限定）→ `verify/AUDIT-QI-A2B.md`（二轮裁决）
- 执行时间：第一轮 2026-12-05；第二轮 2026-12-07 14:21–15:45（归档根目录名沿建建档日 20261205，不改档）

---

## 一、裁决

| 块 | 裁决 | 依据 |
|---|---|---|
| QI-A 文生图（2512 FP8） | **PASS（限定口径 = R2 内容方向候选）** | 10 张正式图无一票否决；评分 63–87 |
| R3 复现 | **PASS（配置级，覆盖 T01/T02/T04）** | 三样本各 3 次同配置执行；同 seed 位级一致、换 seed 有变化 |
| QI-B 编辑（Edit-2511 fp8mixed） | **FAIL（整体）**：B2 93 分 PASS、B5 70 分 PASS（限定）；B1 一票否决 FAIL、B3 71 FAIL、B4 64 FAIL | B1 背景出现电杆电线（§6 禁 / §9 严重年代错误）；B3 指令核心未执行；B4 未要求区大面积漂移 |
| R4 双图编辑 | **PASS（能力与资源）**，产物不可直接作分镜首帧 | 552 s / 峰值 6903 MiB / 无 OOM；输出 1392×752 不达首帧双档（3200×1792、2736×1532） |
| WP-11.5 生产适配评估 | **可进入**（携带 Edit 能力边界清单） | §10 四要素 20/20 齐 |

一句话：**文生图可作候选，编辑路线不能直接进生产**——变背景会混入现代元素、只改一处的约束大面积失效，且输出被压到 1MP。

## 二、覆盖矩阵（相对 WP-11 §7/§8/§5）

| 项 | 状态 | 说明 |
|---|---|---|
| QI-T01 江砚定妆/面部 | ✅ 5 次 | 63/68/71 分，四缺陷跨 seed 稳定 |
| QI-T02 老周婆定妆 | ✅ 3 次 | 87/72/76 分，本批最高 93（编辑加道具） |
| QI-T03 韩家孝子 | ⚠ 部分 | 哭后态定妆 70、面部 85；**哭前态 BLOCKED（角色卡无该状态提示词）** |
| QI-T04 韩家门口 | ✅ 3 次 | 73/76/70 分；幡形制 3/3 错 |
| QI-T05 灵堂 | ✅ 2 次 | 文生图 65；编辑修窗纸 64（大面积漂移） |
| QI-T06 白幡道具 | ❌ **BLOCKED** | 剧本 §3 仅 7 个道具提示词（纸人/纸马/纸屋/铜钱盘/牌位/炭灰/黄纸），无白幡；出处唯一规则下不得自造 |
| QI-T07 江砚局部编辑 | ✅ 1 次 | 76 分但**一票否决**（背景现代电杆电线） |
| QI-T08 老周婆局部编辑 | ✅ 1 次 | 93 分 PASS（加旧木凳+白布包，其余零漂移） |
| QI-T09 同人物角度变化 | ✅ 1 次 | 70 分 PASS（身份保持成立；足部被裁） |
| QI-T10 分镜首帧 | ⚠ 能力验证 | 双图融合 73 分；1392×752 不可作首帧资产 |
| §8.1 A1 / A2 / A3 | A1 ✅；A2 ❌ BLOCKED；A3 已取消 | A2 Lightning 4 步：官方两仓库均无模板所写 2512/2511 LoRA（见 §六） |
| §8.2 B1–B5 | ✅ 全部执行 | 2 PASS / 3 FAIL |
| §5 R1–R4 | R1 ✅ R2 ✅ R3 ✅ R4 ✅ | R4 = 双图编辑，资源可行 |
| §10 WP-11.0–11.5 | 0–11.4 ✅（11.4 的 Lightning 档缺）；11.5 待启动 | 环境、权重盘点、基线、Edit、对照均落档 |

## 三、环境与权重（实测）

| 项 | 值 | 取证 |
|---|---|---|
| ComfyUI 内核 | 0.42.5，commit `483dae43` | `comfyui_version.py`、`git rev-parse HEAD` |
| 整合包目录 | `ComfyUI-aki-v3.2`（目录名，无 3.2 标识文件） | `ls` |
| Python / torch / CUDA | 3.13.11 / 2.13.0+cu130 / 13.0 | 内嵌解释器 |
| GPU / 驱动 | RTX 5060 8151 MiB / 610.88 | `nvidia-smi` |
| 内存 / 页面文件 | 65418 MB / C: 固定 9728 MB | `Win32_OperatingSystem`、`Win32_PageFileUsage` |
| 启动参数 | `--port 8188 --disable-auto-launch --lowvram` | 两次启动日志 |

权重（`model_manifest.json`，sha256 与 ModelScope 清单逐个相等）：

| 组件 | 文件 | 精度 | 字节 | 许可证 |
|---|---|---|---:|---|
| 2512 DiT | qwen_image_2512_fp8_e4m3fn.safetensors | FP8 E4M3FN | 20,430,679,144 | apache-2.0 |
| 文本编码器 | qwen_2.5_vl_7b_fp8_scaled.safetensors | FP8 scaled | 9,384,670,680 | apache-2.0 |
| VAE | qwen_image_vae.safetensors | FP32 | 253,806,246 | apache-2.0 |
| Edit DiT | qwen_image_edit_2511_fp8mixed.safetensors | FP8 mixed | 20,533,762,817 | apache-2.0 |

BF16 各档按裁定不纳入本机验证（提交峰值推算 ≈82.2 GB > 上限 75.1 GB）。

## 四、全部 20 个实验

| # | 实验 | 模式 | 分辨率 | 步数/cfg | 耗时 | 峰值 | 分 |
|---|---|---|---|---|---:|---:|---:|
| 1 | EXP-R1-smoke | T2I | 512×288 | 4 / 4 | 71.0 s | 7319 | 63（R1，不作画质结论） |
| 2 | EXP-A1-01 | T2I | 1024×576 | 20 / 4 | 81.1 s | 7160 | 68 |
| 3 | EXP-A1-02 | T2I | 1328×744 | 50 / 4 | 288.7 s | 7221 | 71 |
| 4 | EXP-A1-03 | T2I | 1328×744 | 50 / 4 | 288.9 s | 7268 | 87 |
| 5 | EXP-A1-04 | T2I | 1328×744 | 50 / 4 | 288.9 s | 7219 | 73 |
| 6 | EXP-R3-01 | T2I | 1328×744 | 50 / 4 | 288.9 s | 7289 | 与 A1-02 **逐字节相同** |
| 7 | EXP-R3-02 | T2I | 1328×744 | 50 / 4 | 284.0 s | 7163 | 68 |
| 8 | EXP-A1-05 | T2I | 1328×744 | 50 / 4 | 370.5 s | 7332 | 70 |
| 9 | EXP-A1-06 | T2I | 1328×744 | 50 / 4 | 295.3 s | 7255 | 85 |
| 10 | EXP-A1-07 | T2I | 1328×744 | 50 / 4 | 293.8 s | 7235 | 65 |
| 11 | EXP-R3-03 | T2I | 1328×744 | 50 / 4 | 349.7 s | 7325 | 72 |
| 12 | EXP-R3-04 | T2I | 1328×744 | 50 / 4 | 293.9 s | 7182 | 76 |
| 13 | EXP-R3-05 | T2I | 1328×744 | 50 / 4 | 298.8 s | 7293 | 76 |
| 14 | EXP-R3-06 | T2I | 1328×744 | 50 / 4 | 293.9 s | 7177 | 70 |
| 15 | EXP-B1-01 | Edit | 1392×752 | 40 / 3 | 410.7 s | 7104 | 76 → **FAIL（否决）** |
| 16 | EXP-B2-01 | Edit | 1392×752 | 40 / 3 | 354.9 s | 7222 | 93 PASS |
| 17 | EXP-B3-01 | Edit | 1392×752 | 40 / 3 | 354.8 s | 7051 | 71 FAIL |
| 18 | EXP-B4-01 | Edit | 1392×752 | 40 / 3 | 354.8 s | 7192 | 64 FAIL |
| 19 | EXP-B5-01 | Edit | 1392×752 | 40 / 3 | 354.9 s | 7209 | 70 PASS（限定） |
| 20 | EXP-R4-01 | Edit×2 图 | 1392×752 | 40 / 3 | 552.0 s | 6903 | 73 PASS（能力） |

T2I 工作流：UNETLoader(fp8)+CLIPLoader(qwen_image)+VAELoader+ModelSamplingAuraFlow(3.1)+EmptySD3Latent+KSampler(euler/simple)，无 LoRA，符合 §8.1 A1。
Edit 工作流：UNETLoader(edit fp8mixed)+CLIPLoader+VAELoader+LoadImage→FluxKontextImageScale→VAEEncode（latent）+TextEncodeQwenImageEditPlus(image1[/image2])+FluxKontextMultiReferenceLatentMethod(index_timestep_zero)+CFGNorm(1.0)+KSampler(euler/simple,40,cfg3)。

## 五、资源结论

- **显存**：T2I 峰值 7160–7332 MiB，Edit 6903–7222 MiB，总 8151 MiB；采样段 GPU 利用率 97–100%，全程无 OOM、无重试（20/20 `execution_success`）。
- **耗时**：T2I 1328×744/50 步 284–371 s；Edit 355–411 s；双图 552 s。
- **系统内存（第一轮实测）**：提交 59.6–61.75 GB（上限 75.1 GB）、页面文件 1411→1404 MiB（净 −7）、Pages/sec 中位 8、单点尖峰 231/1246 落在权重读盘 4 s 内 → 无持续换页。
- **缺口**：第二轮 13 个 run **只有 GPU 三列**，系统级采样 0/13（§5 的 RAM/提交/页面文件/CPU/SSD 未采）——这是本轮的口径倒退，已记录。

## 六、不可执行项（BLOCKED，均缺前置，非模型问题）

| 项 | 依据 | 放行条件 |
|---|---|---|
| QI-T06 白幡道具 | 剧本 §3 道具特写仅 7 段（纸人 :344 / 纸马 :352 / 纸屋 :360 / 铜钱盘 :368 / 牌位 :376 / 炭灰 :384 / 黄纸 :392），无白幡；出处唯一规则禁止自造 | Owner 授权补写白幡道具提示词 |
| T03 哭前态 | `cast/韩家孝子.md` 无「哭前态」提示词段落（第 16 行「哭」属配音音色） | Owner 授权在角色卡补状态提示词 |
| A2 Lightning 4 步 | Comfy-Org/Qwen-Image_ComfyUI 全量 23 文件**无 loras 树**；Edit 仓库 6 个 LoRA 全为 **2509** 系列；第三方仓库只有 Qwen-Image-2509 与 Qwen-Image（非 2512）Lightning；本地 0 文件 | 官方发布 2512/2511 版 LoRA，或 Owner 明示改用 2509 兼容档并单独评估兼容性 |

## 七、跨 seed 稳定缺陷（§12 已关闭「换 seed 重抽」）

- **江砚**：性别观感偏中性偏女；眉心疤呈暗红非浅白；头顶发髻/麻绳被上缘裁切；麻绳成头带式绕头顶（提示词为脑后束起）。
- **老周婆**：嘴角未向下撇（两 seed 均微上扬）；痣上三根短毛不可辨（2/2）；银簪两根（2/2）；唇上髭影（2/2）。
- **韩家门**：白幡呈破损三角旗非素白长垂幡（3/3）；幡角未扫狮嘴（2/2）；挂高位非「挂得很低」（2/2）；「上方灰天、两侧屋檐上缘相接」3/3 未达成；风痕不可判（3/3）。
- 跨 seed **会变**的项（故不可判为稳定缺陷）：老周婆痣侧（左/右）、花袄有花/素红；韩家门拴马石形状、杆顶矛尖。

## 八、编辑能力边界（§8.2 核心产出）

| 实验 | 未要求区漂移 | 结论 |
|---|---|---|
| B1 改背景 | 电杆×2（x≈600 / x≈990）、电线横越右上天空、橙红招牌状色块 | **一票否决**（§6 禁电线 / §9 严重年代错误）；改背景类指令在未加时代约束前不得批量用 |
| B2 加道具 | 无实质漂移（脸/皱纹/痣/花袄/袖套/红布/裤鞋/影子逐项一致） | 局部加物件可控，**唯一 PASS 的高分场景** |
| B3 改幡 | 编辑区内第二面小旗被移除；建筑/石狮/拴马石/素匾/门板/人群/天空/雪泥逐项一致 | 形制改对了，但**悬挂点未改到门楣右端**（指令核心未执行） |
| B4 修窗纸 | 5 项：光由暖阳变阴冷、纸屋由彩釉改灰白、蜡烛由熄变燃、纸鸡底座改木龛、窗纸破角**未补** | 「只改一处」失效：既漂移又没改对 |
| B5 转面 | 足部以下被裁（1.85:1 重构图） | 身份保持成立，构图需回退 |
| R4 双图 | 门内邻里 7→2–3 人；站位居中非右侧 1/3 | 融合能力成立；构图可控性不足 |

**分辨率副作用**：`FluxKontextImageScale` 把 3200×1792 输入压到约 1 MP，**全部 Edit 输出固定 1392×752**。凡编辑产物要回资产库，必须过放大环节；WP-11.5 接入方案必须包含这一步。

## 九、需裁定事项

1. **稳定缺陷处置**（江砚 4 项 / 老周婆 3 项 / 韩家门 4 项）：改提示词（提示词逐字取自角色卡，改动需授权）/ 后期修图 / 接受现状——三选一，按 §12 不能再靠换 seed。
2. **Edit 路线是否继续投入**：现有证据是「加物件可用、改背景/改布局不可控」。若继续，需要为编辑指令加入时代负向约束（如「不出现电线、电杆、现代招牌」）并重测 B1/B4；若不继续，Edit 只保留 B2 类用法。
3. **生产分辨率**：Edit 输出 1392×752，是否需要在本机接超分（或改 scale 节点）后才有资格进资产库。
4. **A2 Lightning**：等官方 2512/2511 LoRA，还是改用 2509 兼容档（需另行兼容性评估）。

## 十、归档与复跑

```text
.temp/model-validation/20261205/WP-11-QWEN/
├── environment.json / model_manifest.json
├── QI-A/{QI-T01,QI-T02,QI-T03,QI-T04,QI-T05}/EXP-*/    14 个实验（T2I）
├── QI-B/{QI-T04,QI-T05,QI-T07,QI-T08,QI-T09,QI-T10}/EXP-*/  6 个实验（Edit）
├── verify/AUDIT-QI-A.md            首轮 BLOCKED
├── verify/AUDIT-QI-A-RECHECK.md    复验 PASS（限定）
├── verify/AUDIT-QI-A2B.md          二轮裁决（含漂移清单/一票否决逐条）
├── verify/crop_A1-03_mole.png
└── REPORT-WP-11-验证报告.md        本文件
```

每个实验目录：`workflow.json` `workflow_sha256.txt` `parameters.json` `prompt.md` `input_manifest.json` `console.log` `resource.csv` `result.json` `acceptance.md` `output/*.png` `contact_sheet/sheet.png`。

复跑：

```powershell
cd F:\comfyui\ComfyUI-aki-v3.2\ComfyUI
..\python\python.exe -s main.py --port 8188 --disable-auto-launch --lowvram
py D:\_code\_pastors\ai-short-drama\.temp\wp11\run_wp11.py '<job 数组 json>'
```

## 十一、取证块

```
引文 | 一票否决项：B1 背景含电线杆与电线，违反 §6「不出现电线、路灯、车辆、现代建筑」 | verify/AUDIT-QI-A2B.md §5；图 .temp/model-validation/20261205/WP-11-QWEN/QI-B/QI-T07/EXP-B1-01/output/EXP-B1-01_wp11edit_00001_.png
数字 | 20 run 全成功；T2I 1328×744/50 步 284–371 s；Edit 355–411 s；双图 552 s；显存峰值 6903–7332 MiB / 8151 MiB | 各 result.json、resource.csv
反向证据 | 同 seed 位级一致 1 组（A1-02 ≡ R3-01，f9bab07b…）；换 seed 有变化 2 组；Edit 输出恒为 1392×752（6/6），输入 3200×1792 → 压缩约 4.2 倍 | 采信理由：位级一致证明采样链路确定；6/6 恒定尺寸证明是 FluxKontextImageScale 的结构性限制，不是随机波动
```
