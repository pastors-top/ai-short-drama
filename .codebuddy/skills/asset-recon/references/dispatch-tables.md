# 分派表读法

> 混淆哈希表与跳转表，会让后面的方法论全部用错。

## 1. 先判断是哪一种

| 特征 | 哈希表（`CMyMap` / `std::unordered_map`） | 跳转表（MSVC `switch`） |
|---|---|---|
| 索引处理 | `mov type,[rcx]` → 哈希运算 → 找桶 → 遍历链 | `cmp ecx,BOUND` / `ja default` |
| 目标装载 | 遍历节点，`mov rax,[node+0x28]` | `mov ecx,[base+idx*4]` |
| 调用 | `call rax`（寄存器间接） | `add rcx,base` / `jmp rcx` |
| 表规模 | 运行时动态 | 编译期固定，项数 = 边界 imm |
| 地址可枚举 | 需解哈希 + 遍历 | **表在数据段，可全量读出** |

**本会话案例**：顶层 `CDPClient::UserMessageHandler`（298 B）是**哈希表**（键→成员函数指针，54 项，map 在 `this+0x6b0`）；而快照子层 `0x1407ccec0`（27,056 B）是**7 张跳转表**（1,041 个 id）。两者混用会让"读跳转表"的方法完全失效。

## 2. MSVC 跳转表的三种形态

### 2.1 负位移取基址（x64 最常见）

```asm
lea  rbx, [rip - k]          ; rbx = ImageBase（不是表基址！）
cmp  ecx, BOUND
ja   default
movzx eax, [rbx + rax + BYTEMAP]   ; 可选：稀疏 id → 稠密 code
mov  ecx, [rbx + rax*4 + DWARRTAB]
add  rcx, rbx
jmp  rcx
```

**推论 1**：`[rbx + rax*4 + TAB]` 里 `rbx` 已是 ImageBase，所以表项是 **RVA**，`目标 = ImageBase + 表项`。

**推论 2**：`BYTEMAP` 是去重优化 —— 相邻多个 id 共用同一个 case body 时，先把 id 映射到稠密 code。**所以"表里 1,041 个 id" 不等于 "1,041 个实现"**。

**本会话实测**：7 张表的边界 imm 分别是 `0x123 / 0x6 / 0xc4 / 0x93 / 0xad / 0x5 / 0xdf`，全部 `ja` 到**同一个** default `0x1407d2682`。

### 2.2 绝对地址表

```asm
lea  rax, [rip + TAB]
mov  rcx, [rax + rdx*8]      ; 8 字节，直接是 VA
jmp  rcx
```

### 2.3 相对偏移表（x86 / 紧凑）

```asm
mov  eax, 0x401000           ; 虚构基址
movsxd rcx, [rax + rdx*4]
add  rcx, rax
jmp  rcx
```

## 3. 解表的验收标准

一项不合格就不能宣称"完全解出"：

- [ ] `default` 分支已定位（`ja` 目标或越界返回）
- [ ] 每个 case 目标都落在 `.pdata` 函数边界**内**（不是"附近"）
- [ ] 表项数 = 边界检查里的 `imm`
- [ ] 无两个 id 共享同一非默认 body（除非 BYTEMAP 去重，需明确说明）
- [ ] 抽样反汇编每个 case 头几条指令，语义合理
- [ ] **召回率证明**：选一个已知密集区，比较"参考枚举里的值"与"解出的 id"

**召回率是最强的一条**。本会话：`0x0001–0x0124` 区间参考枚举有 205 个值，解出 205 个，**缺失 0** —— 这一个数字就证明了索引变换和表基址都对。如果没有它，"解出 1,041 个 id"可能只是"解出了 1,041 个垃圾"。

## 4. 哈希容器

`CMyMap` 在内存里是**桶数组 + 链**：

```asm
imul reg, id, 0x0c           ; sizeof(entry) = 12
add  reg, [rsp+0x??]         ; 桶基址
```

桶数通常 `2^k`（`0x10` / `0x100`）。链节点形如 `{next, key, value}`。

**静态恢复注册表**：

1. 找构造函数里的 map 基址：`lea rbx, [rsi + 0x6b0]` 之类
2. 找注册调用：`mov edx, <key>` / `lea r8, [handler]` / `call <setter>`
3. **注意内联**：部分注册被 MSVC 内联展开，不走 setter —— 只找 setter 调用边会**漏**（本会话 48 条走 setter + 6 条内联 = 54）

**反向陷阱**：用"向后 24 字节窗"找"这个 key 属于哪个 setter 调用"不安全 —— setter 可能在 key 之后 >24 B，会把 setter 项静默降级成 inline，产生幻影重复键。**必须前向扫 80 字节，并与原始 `E8` 边数交叉核对。**

## 5. RTTI 定位类与虚表

```
.?AVCClassName@@   →  TypeDescriptor（名字）
   TD - 16 = RVA 前缀
CompleteObjectLocator { signature=1, offset=0, pTypeDescriptor(RVA!) }
vftable[-1] = COL 指针
vftable[0]  = 析构 / 首个虚函数
```

**关键坑**：x64 的 `CompleteObjectLocator.pTypeDescriptor` 是 **32 位 RVA**，不是 64 位 VA。按 qword 搜会**全 0 命中**。

**非多态类没有 vftable**。lambda 本身不是多态类型；带 vftable 的是包装类 `std::_Func_impl_no_alloc<lambda,...>`。要找 `Send*` 的代码地址，路径是：

```
方法名 → 包装类修饰名 → TD → COL → vftable → 扫 .text 找指向 vftable 的 lea → 所在 .pdata 函数
```

## 6. 扫 RIP 相对 `lea` 的正确写法

```js
if (b[i] !== 0x48 && b[i] !== 0x4c) continue;   // REX.W / REX.WR
if (b[i + 1] !== 0x8d) continue;                 // lea
if ((b[i + 2] & 0xc7) !== 0x05) continue;        // modrm: mod=00, rm=101
const target = instrRva + 7 + b.readInt32LE(i + 3);
```

**写死 `b[i+2] === 0x05` 会漏掉 `lea rcx`（`0x0d`）、`lea r8`（`0x05` 带 REX.R）等。** 本会话一个 285 B 的函数因此被判定"找不到 vftable"，实际在 +134 处是 `48 8d 0d`（`lea rcx`）。

## 7. 用 `cmp reg, imm` 找业务函数是无效的

本会话实测：`DST_ADJDEF_RATE`(72) 在 **3,583 个站点 / 2,013 个函数**里出现。噪声彻底淹没信号。

**正确做法**：

1. 找**字符串**（`"文件名.xxx"`、`"%s_%s"`）的 xref
2. 从 xref 向上找函数入口（`.pdata`）
3. 看该函数里字面量数量：少 = 纯工具函数，多 = 业务函数
4. 有多个候选时，用**结构签名**区分（如"必须同时读三个数组字段"）
