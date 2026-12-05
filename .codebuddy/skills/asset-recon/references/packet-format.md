# 报文格式逆出

## 1. 定位 `Send*` 函数

两条独立路径，**必须都走通**：

**路径 A — 字符串 xref**：函数里的格式串（`"Set ShopCost (0.5 ~ 2.0) : %f"`）能直接把函数归类。但 release 构建里大量 handler **没有专属字符串**。

**路径 B — RTTI 链**（更可靠）：

```
类方法名 → std::_Func_impl_no_alloc<lambda,...> 修饰名
        → TypeDescriptor (名字起始 − 16 = RVA)
        → CompleteObjectLocator (signature==1, pTypeDescriptor 是 u32 RVA)
        → vftable (= COL 命中位置 + 8，因为 vftable[-1] 存 COL)
        → 扫 .text 找指向 vftable 的 lea
        → .pdata 定位所在函数
```

本会话用路径 B 解出 5 个函数，**每个 60–285 B**，vftable 全在 `0x1410cd8xx` 区间。

## 2. 提取报文类型

典型形态（本会话 5 个里 4 个如此）：

```asm
48 8d 05 <disp32>     ; lea rax, [rip+disp32]  → _Func_impl vftable
ba <imm32>            ; mov edx, imm32         → 报文类型
e8 <rel32>            ; call 通用派发器
```

偏移 +15 或 +19 处即报文类型。

**但不要假设总是相邻**。本会话第 5 个函数：

| 函数 | vftable lea | 报文类型 imm | 间隔 |
|---|---|---|---|
| `SendRarityFusion` | +19 | +23 | 4 B，相邻 |
| `SendRarityReset` | +19 | +23 | 4 B，相邻 |
| `SendRarityUpgrade` | +15 | +19 | 4 B，相邻 |
| `SendDismantleMarketBuy` | +15 | +19 | 4 B，相邻 |
| `SendDismantleMarketQuery` | **+134** | **+247** | **113 B，不相邻** |

而且 +134 处是 `48 8d 0d`（**`lea rcx`**，modrm `0x0d`），不是 `48 8d 05`。校验器写死 `0x05` 就直接跳过了这个站点 —— 这是本会话真实踩过的坑。

## 3. 报文语义的三条内部一致性检查

编号不是随机的，可以用**邻近性**做弱验证：

| 现象 | 本会话实例 |
|---|---|
| 查询/购买配对相邻 | `SendDismantleMarketQuery` `0x38e` / `Buy` `0x38f` |
| 同类操作族相邻 | `SendRarityReset` `0x303` / `Fusion` `0x304` |
| 参数个数不同的族分开 | `Upgrade` `0x324`（单参）vs 三参的 `0x303/0x304` |

这些只能作为**弱佐证**，不能作为主要证据。

## 4. 报文 id 不可移植（最重要的警告）

**上游做过重新编号，就不能套用参考枚举名。**

本会话检查：把解出的 54 个 `CDPClient` 键与参考 `msghdr.h` 的 `PACKETTYPE` 求交：

| 检验 | 命中 |
|---|---|
| 精确匹配 | **2/54** |
| 低 16 位对齐 | 2/54 |

对照：同一批键与 `SNAPSHOTTYPE` 匹配 **19/54** —— 看起来是强信号。**但这是密度假象**：

```
键域范围 0x10..0x389，宽 890
SNAPSHOTTYPE 有 200 个值落在该区间 → 局部密度 22.5%
密度模型期望 = 54 × 22.5% = 12.1
整集平移 +1..+64 的命中均值 = 17.91/54
平移 +7 时 = 23/54  ← 比真实值 19 还高
```

**结论：19 与"随机"不可区分。原始命中数绝不能当语义证据。**

**必做的零假设检验**：

1. 算目标枚举在**键域范围内**的密度（不是全 2¹⁶）
2. 用密度算期望命中数
3. 把整个键集**平移** +1..+64，看命中数分布
4. 只有当真实值**显著超出**平移分布上界，才算信号

## 5. 报文载荷布局

### 5.1 定长字段

从 `CAr >>` 序列读：

```asm
mov  ecx, [rcx]        ; 读 u32
cmp  eax, 0x4          ; 剩余字节检查
mov  r15d, [rax]       ; 取值
```

### 5.2 变长/数组

```asm
mov  edx, 0xb8         ; sizeof(元素) = 184
mov  r8d, 0x22         ; 元素数 = 34
call <array ctor>      ; 构造数组
```

**用常数互证**：`34 × 184 = 6,256`，栈帧 `sub rsp, 0x18e0 = 6,368`，余量 `112` 字节给局部变量 —— 两个独立常数推出同一个元素尺寸，才算验证。

### 5.3 嵌套序列化

`call <Serialize>` 把对象序列化进 `CAr`：

```asm
lea  rdx, [rsp+0x??]   ; 源对象
mov  rcx, r8           ; CAr*
call <CItemElem::Serialize>
```

**这类调用是载荷布局的真正来源**，必须单独反编译。参考源码里的对应函数（如 `ObjSerialize.cpp`）可作交叉验证，但**格式可能已改**（本会话：参考 16 B 的 `EQUIP_INFO` 在 GR 是 20 B）。

### 5.4 时间字段的位宽陷阱

参考源码里 `time_t` 在传输格式中常固定为 **4 字节**（32 位），但 LP64 编译下 `sizeof(time_t) == 8`。**按 8 字节解析会整体错位**，且错位后的值仍"看起来像数"。

## 6. 校验器写法

```js
// 逐字节验，不要只验"函数存在"
eq('SendRarityFusion starts with 4c8bdc', '4c8bdc', () => hex(fnRva, 3));
eq('SendRarityFusion ends with c3', 'c3', () => hex(fnRva + size - 1, 1));
eq('SendRarityFusion packet type', 0x304, () => readImm32(fnRva + 23));
eq('vftable COL signature is 1', 1, () => readUInt32(vftable - 12));
```

**断言必须可复算**：给出 `RVA`、字节串、偏移，别人能重新读到同一个值。
