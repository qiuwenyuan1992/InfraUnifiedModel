#!/usr/bin/env python3
"""cloudbee adapter（机械版 v1）：232 条告警规则映射表 → alert_mappings。

架构定位（docs/kg/README.md 分层）：
  raw 策略池（不可变） → 字典（本体，人工 PR） → 本脚本（视图，机器生成）
  本体是资产、策略是视图；adapter 只能映射到已存在的 stable_code，不得发明码。

输入：raw/server/告警规则映射表.json（232 条，id⊆cloudbee 926 策略池）
输出：raw/server/alert_mappings.json（Git 事实源，3b 阶段才落库）
  - mappings: [{strategy_id, signature, stable_code, rule_id, adapter_version}]
  - unmapped 三桶（2026-11-23 拍板）+ excluded（2026-12-01 拍板）：
    parse_fail   表达式解析不出 signature
    adapter_gap  码存在但机械规则够不着（需业务知识/LLM 判别——闭卷考试的靶子）
    dict_gap     字典真没有对应码（含"处置结果不建码"裁决类）
    excluded     寿命类/盘保护态等非故障语义（不入隔离队列，2026-12-01 考试裁决）

硬约束：
  1. 所有 mapped stable_code 必须 ∈ 服务器字典表行（脚本内断言，违者直接报错退出）
  2. 每条映射带 adapter_version（历史 feedback/证据挂映射，换版可追溯）

用法：python3 cloudbee_adapter.py   （在 docs/kg/adapters/ 下运行）
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
KG = os.path.dirname(HERE)
MAP_IN = os.path.join(KG, "raw/server/告警规则映射表.json")
DICT_MD = os.path.join(KG, "故障字典-服务器.md")
OUT = os.path.join(KG, "raw/server/alert_mappings.json")

ADAPTER_VERSION = "cloudbee-mechanical-v4:2026-12-01"
# v4：区分确证卷状态与否定筛选。
# v3：时钟限制按 DCGM 位值识别，不再把功耗读数或时钟事件当作 Xid。

# ---------- 字典码表（硬约束 #1 的判据） ----------
def load_dict_codes():
    txt = open(DICT_MD).read()
    return set(re.findall(r"^\|\s*`([a-z0-9_.]+)`", txt, re.M))

DICT = load_dict_codes()

# ---------- 规则表（机械映射；rule_id 可追溯） ----------
# 形态分类依据 2026-11-23 摸底（/tmp/shape_exprs.py 全量形态分布）
RULES_METRIC = {
    # GPU/NVIDIA DCGM
    "DCGM_FI_DEV_ECC_DBE_VOL_TOTAL": ("gpu.ecc.vram.multi_bit", "dbe-vol"),
    "DCGM_FI_DEV_ECC_DBE_AGG_TOTAL": ("gpu.ecc.vram.multi_bit", "dbe-agg"),
    "DCGM_FI_DEV_MEMORY_STATUS": ("mtgpu.mem.status", "mem-status"),  # 字典 mtgpu.mem.status 观测值即 MEMORY_STATUS==1
    # MLU 寒武纪
    "mlu_aggr_dram_ecc_dbe_count": ("mlu.ecc.dram.dbe", "mlu-dram-dbe"),
    "mlu_aggr_sram_ecc_threshold_exceed": ("mlu.ecc.sram.agg", "mlu-sram-agg"),
    "mlu_memory_voltage": ("mlu.voltage.abnormal", "mlu-volt"),
    "mlu_soc_voltage": ("mlu.voltage.abnormal", "mlu-volt"),
    "mlu_core_voltage": ("mlu.voltage.abnormal", "mlu-volt"),
    "mlu_chip_temperature": ("mlu.temp.chip_over", "mlu-temp"),
    "mlu_memory_temperature": ("mlu.temp.chip_over", "mlu-temp"),
    "mlu_power_usage": ("mlu.power.current.limit", "mlu-power"),
    "mlu_core_current": ("mlu.power.current.limit", "mlu-power"),
    "mlu_soc_current": ("mlu.power.current.limit", "mlu-power"),
    "mlu_memory_current": ("mlu.power.current.limit", "mlu-power"),
    "mlu_thermal_slow_down": ("mlu.thermal.throttle", "mlu-throttle"),
    "mlu_over_temp_under_clock_total": ("mlu.thermal.throttle", "mlu-throttle"),
    "mlu_over_temp_power_off_total": ("mlu.temp.chip_over", "mlu-poweroff"),
    # NPU 昇腾
    "npu_chip_info_health_status": ("npu.health.degraded", "npu-health"),
    "npu_chip_info_network_status": ("npu.link.down", "npu-link"),
    "npu_chip_info_link_status": ("npu.link.down", "npu-link"),
    # v2 考试确认：DCGM remapped rows 族 / MLU repair 族
    "DCGM_FI_DEV_UNCORRECTABLE_REMAPPED_ROWS": ("gpu.ecc.vram.multi_bit", "dbe-remapped"),
    "DCGM_FI_DEV_ROW_REMAP_FAILURE": ("gpu.ecc.vram.multi_bit", "row-remap-fail"),
    "mlu_repair_failure": ("mlu.ecc.dram.dbe", "mlu-repair"),
    "mlu_repair_pending": ("mlu.ecc.dram.dbe", "mlu-repair"),
    "mlu_repair_retire_pending": ("mlu.ecc.dram.dbe", "mlu-repair"),
    # 补码 2 落库后转规则（514e157 补码，2026-12-01 拍板转 mapped）
    "DCGM_FI_DEV_NVSWITCH_FATAL_ERRORS": ("gpu.nvswitch.fatal", "nvswitch-fatal"),
    "mlu_mlulink_link_down_total": ("mlu.link.down", "mlu-link-down"),
}

# $.path JSON 路径 → 码（v2：classify 已 normalize，规则用归一点路径形态）
RULES_PATH = [
    (r"^\$\.mem_ce_counter\.ce_(delta|count)", "server.memory.ce", "mem-ce"),
    (r"^\$mem_ce_counter\.ce_delta", "server.memory.ce", "mem-ce"),
    (r"^\$\.mem_ce[\[\.]", "server.memory.ce", "mem-ce"),       # [:] 归一后为 .
    (r"^\$\.mem_ue[\[\.]", "server.memory.ue", "mem-ue"),
    (r"^\$\.gpu_ue[\[\.]", "gpu.ecc.vram.multi_bit", "gpu-ue"),
    (r"^\$\.gpu_temp", "gpu.temp.limit", "gpu-temp"),
    (r"^\$\.gpu-temp-error[\[\.]", "gpu.temp.limit", "gpu-temp"),
    # v2 考试确认：SRAM/DRAM remap 族（dbe→不可纠正 / correctable 高计数→ECC 反复）
    (r"^\$\.sram_(pcie_source|uncorrectable)", "gpu.xid.149", "sram-ue"),
    (r"^\$\.dram_uncorrectable_volatile", "mlu.ecc.dram.dbe", "dram-ue-vol"),
    (r"^\$\.dram_uncorrectable_aggregate", "gpu.ecc.vram.multi_bit", "dram-ue-agg"),
    (r"^\$\.dram_correctable_volatile", "gpu.xid.95", "dram-ce-vol"),
    (r"^\$\.disk_status\.predictive_failure", "storage.disk.predictive_failure", "ds-pred"),
    (r"^\$\.disk_status\.media_error", "storage.disk.media_error", "ds-media"),
    (r"^\$\.disk_smart\.percentage_used", "storage.ssd.write_wear", "ssd-wear"),
    (r"^\$\.disk_smart\.available_spare", "storage.disk.predictive_failure", "ds-spare"),
    (r"^\$\.disk_smart\.critical_warning", "storage.disk.predictive_failure", "ds-critwarn"),
    # v2 考试确认：overall_health 否定式（非 PASSED）→ 盘故障
    (r"^\$\.disk_details\.overall_health", "storage.disk.fault", "overall-health"),
    (r"^\$\.nvlink_state_all_down", "gpu.nvlink.p2p.error", "nvlink"),
]

# disk_state 状态值 → 码（值域分派，规则显式列出）
DISK_STATE_MAP = {
    "Failed": ("storage.disk.fault", "st-failed"),
    "Fault": ("storage.disk.fault", "st-fault"),
    "Offline": ("storage.disk.fault", "st-offline"),
    "Predictive   Failure": ("storage.disk.predictive_failure", "st-pred"),
    "Predictive Failure": ("storage.disk.predictive_failure", "st-pred"),
    "Unconfigured (bad)": ("storage.disk.unconfigured_bad", "st-ubad"),
    "UBad": ("storage.disk.unconfigured_bad", "st-ubad"),
    "UBUnsp": ("storage.disk.unconfigured_bad", "st-ubunsp"),
    "Foreign": ("storage.disk.foreign", "st-foreign"),
    "Cfgincompat": ("storage.disk.cfgincompat", "st-cfgin"),
    "OffIn": ("storage.disk.fault", "st-offin"),
}

# SMART 属性编号 → 码
SMART_ID_MAP = {
    "5": ("storage.disk.predictive_failure", "smart-5"),
    "184": ("storage.disk.media_error", "smart-184"),
    "187": ("storage.disk.media_error", "smart-187"),
}

# 提示词正则（光模块/PCIe/RAID）
RULES_EXPR = [
    (r"current_RX_power|network_optical_channel\[1-4\]_r_x_power", "server.optical.rx_power.abnormal", "opt-rx"),
    (r"network_optical_channel\[1-4\]_t_x_power", "server.optical.tx_power.abnormal", "opt-tx"),
    (r"DCGM_FI_DEV_PCIE_(LINK_GEN|MAX_LINK_WIDTH)", "pcie.link.degrade", "pcie-degrade"),
    (r"delta\(mlu_pcie_current_(width|speed)", "mlu.pcie.link.degrade", "mlu-pcie-degrade"),
    (r"delta\(mlu_machine_mlu_nums", "mlu.offline", "mlu-drop"),
    (r"abs\(delta\(machine_npu_nums", "npu.offline", "npu-drop"),
    (r"count by \(instance, modelName\) \(DCGM_FI_DEV_GPU_UTIL\)|count by \(instance\) \(DCGM_FI_DEV_GPU_UTIL\)", "gpu.slot.drop", "gpu-count-drop"),
    (r"max_over_time\(npu_chip_link_up_num", "npu.link.down", "npu-link-flap"),
    (r"\$\.raid_card\.", "storage.raid.bbu.depleted", "raid-bbu"),
    (r"\$\.increase_errors", "server.nic.crc_error", "nic-errors"),
    # v2 考试确认：lost 掉件族——*_error == lost 是实体掉件语义（推翻 v1"采集通道"误判）
    (r"^\$\.gpu_error\s*==\s*lost", "gpu.slot.drop", "lost-gpu"),
    (r"^\$\.memory_error\s*==\s*lost", "server.memory.slot.drop", "lost-mem"),
    (r"^\$\.power_error\s*==\s*lost", "server.psu.input_lost", "lost-psu"),
    (r"^\$\.disk_error\s*==\s*lost", "storage.raid.pd.missing", "lost-disk"),
    (r"^\$\.net_error\s*==\s*lost", "server.nic.link_down", "lost-nic"),
    # v2 数据质量注记：2464/2465 原始表达式在映射表里即截断（network_optical_channel[1...），
    # 考试判 rx 光功率——按截断形态匹配（normalize 点折叠后 [1... → [1.，模式取 [1\.）
    (r"network_optical_channel\[1\.", "server.optical.rx_power.abnormal", "opt-rx-trunc"),
]

# NPU 错误码：字典兜底码 npu.errcode.nonzero（§六待补：值域细分待昇腾内部文档）
NPU_ERRCODE_METRIC = "npu_chip_info_error_code"

# XID 值别名（字典 §八 2026-11-17 评审：119/120 合并，处置一致）
XID_ALIAS = {"120": "119"}

def normalize(e):
    """v2 路径形态归一（闭卷考试实证形态）：[:]. / []. / [?]. 等数组下标统一为点路径。
    例：$.disk_smart.[:].percentage_used → $.disk_smart.percentage_used"""
    e = re.sub(r"\[:\]\.?|\[\]\.?|\[\?\]\.?", ".", e)
    return re.sub(r"\.{2,}", ".", e)

# 闭卷考试（2026-11-23）判无对应码、且 2026-12-01 拍板"不建码/转 excluded"的形态：
# 留 pending 复核（dict_gap）：sram_correctable 趋势信号、other_error 计数、XID 1 无表行（classify XID 分支）
# 转 excluded（考试裁决不建码）：寿命类（SMART 9 / power_on_hours——非故障）、盘保护态（受盾/未知/不支持）
EXAM_DICT_GAP = [
    (r"^\$\.sram_correctable", "SRAM 可纠正——趋势信号，字典无码"),
    (r"disk_status\.other_error", "other_error 计数——字典无码"),
]

# excluded（2026-12-01 拍板）：观察/寿命/保护态类，不进编码也 不进隔离队列（非待复核项）
EXCLUDED = [
    ((r"(smart_info|disk_smart)\.9\."), "excl-lifetime", "SMART 9 通电时长——寿命类非故障"),
    (r"power_on_hours", "excl-lifetime", "通电时长阈值——寿命类非故障"),
    (r"state == (CFShld|Configured - shielded|Unknown|Unsupport)", "excl-disk-protected", "盘保护/未知态——非故障语义（受盾/未知/不支持）"),
]

# DCGM v4.7.0 dcgm_fields.h：只编码有明确限频语义的位；同步/时钟配置等不单独报异常。
CLOCK_BITS = {0x04: "sw-power-cap", 0x08: "hw-slowdown", 0x20: "sw-thermal",
              0x40: "hw-thermal", 0x80: "hw-power-brake"}
CLOCK_METRIC = r"DCGM_FI_DEV_(?:CLOCK_THROTTLE|CLOCKS_EVENT)_REASONS"


def classify(expr, fault_type):
    """返回 (code, rule_id) 或 (None, bucket)——bucket ∈ parse_fail/adapter_gap/dict_gap。"""
    e = normalize(expr.strip())

    # 卷状态先于通用规则：只接收完整等式，可带单个工具条件；不从 OR 或排除列表推定状态。
    if re.search(r"\$\.(?:vd_state|vd_fw|raid_tools)\b", e):
        m = re.fullmatch(r"(?:\$\.raid_tools\s*==\s*(\w+)\s+AND\s+)?"
                         r"\$\.vd_state\.state\s*==\s*(Degraded|Failed|Interim Recovery)", e)
        if m:
            tool, state = m.groups()
            if state == "Degraded":
                return "storage.vd.degraded", "vd-degraded"
            if state == "Failed":
                return None, ("dict_gap", "虚拟盘确证 Failed，字典无卷失败码")
            if tool == "ssacli":
                return "storage.vd.rebuilding", "vd-rebuild"
        if "$.vd_fw" in e:
            return None, ("adapter_gap", "vd_fw 筛选未确证虚拟盘状态")
        if re.search(r"\$\.vd_state\.state\s*!=\s*Optimal\b", e):
            return None, ("adapter_gap", "排除 Optimal 不能确定具体虚拟盘状态")
        return None, ("adapter_gap", "表达式未确证单一可映射的虚拟盘状态")

    # 1) XID 值域分派（观测族 og:dcgm-xid / og:mtgpu-xid）
    m = re.match(r"^DCGM_FI_DEV_XID_ERRORS\s*==\s*(\d+)", e)
    if m:
        v = int(m.group(1))
        if v >= 16777220:
            code = f"mtgpu.xid.{v}"
        else:
            alias = XID_ALIAS.get(str(v), str(v))
            code = f"gpu.xid.{alias}" if alias != str(v) else f"gpu.xid.{v}"
        if code in DICT:
            return code, "xid-value"
        return None, ("dict_gap", f"XID {v} 无字典表行")

    if re.search(rf"\b{CLOCK_METRIC}\b", e):
        m = re.fullmatch(rf"{CLOCK_METRIC}\s*==\s*(0[xX][A-Fa-f0-9]+|[0-9]+)", e)
        if m:
            literal = m.group(1)
            mask = int(literal, 16 if literal.lower().startswith('0x') else 10)
            # 字段 112 只接受已知位，避免将 DCGM 空值/未知掩码当成置位。
            if mask <= 0x1ff:
                active = [name for bit, name in CLOCK_BITS.items() if mask & bit]
                if active:
                    return "gpu.clock.throttled", "clock-reasons:" + "+".join(active)
                return None, ("excluded", "无异常限频位：无置位、空闲、配置或同步状态")
        return None, ("adapter_gap", "表达式未筛明确切的 DCGM 限频位")

    if re.match(r"^\$\.gpu_power\..*?Power Draw\s*(?:>=|>)", e):
        return None, ("dict_gap", "GPU 功耗读数过阈：字典无对应码，不能证明限频或 POWER_CAP 置位")

    # 1.5) 闭卷考试判定的 dict_gap 形态（先于码族兜底，待人工复核）
    for pat, why in EXAM_DICT_GAP:
        if re.search(pat, e):
            return None, ("dict_gap", why)

    # 1.6) excluded 形态（2026-12-01 拍板不建码——寿命/保护态，不入隔离队列）
    for pat, rid, why in EXCLUDED:
        if re.search(pat, e):
            return None, ("excluded", f"{rid}：{why}")

    # 2) 指标名精确规则
    m = re.match(r"^(?:delta\()?([A-Za-z_][A-Za-z0-9_]*)\s*(?:\)|)\s*(==|>=|<=|>|<|!=)", e)
    if m and m.group(1) in RULES_METRIC:
        code, rid = RULES_METRIC[m.group(1)]
        return code, rid

    # 3) NPU 错误码兜底
    if m and m.group(1) == NPU_ERRCODE_METRIC:
        return "npu.errcode.nonzero", "npu-errcode-bucket"  # 注：值域细分待字典§六补

    # 4) SMART 属性编号
    m = re.search(r"smart_info\.(\d+)\.", e)
    if m:
        if m.group(1) in SMART_ID_MAP:
            return SMART_ID_MAP[m.group(1)]
        return None, ("adapter_gap", f"SMART {m.group(1)} 无规则")  # 9=通电时长等，码在但需业务判定
    m = re.search(r"\$\.disk_smart\.\[?\]?:?\.?(\d+)\.", e)
    if m:
        if m.group(1) in SMART_ID_MAP:
            return SMART_ID_MAP[m.group(1)]
        return None, ("adapter_gap", f"SMART {m.group(1)} 无规则")

    # 5) disk_state 状态值
    m = re.search(r"\$\.disk_state\[?\]?:?\.?state == (.+)$", e)
    if m:
        val = m.group(1).strip()
        if val in DISK_STATE_MAP:
            return DISK_STATE_MAP[val]
        return None, ("adapter_gap", f"盘状态 '{val}' 无规则")  # CFShld/OffIn/Unknown 等

    # 6) $.path 规则
    for pat, code, rid in RULES_PATH:
        if re.search(pat, e):
            return code, rid

    # 7) 表达式全文规则
    for pat, code, rid in RULES_EXPR:
        if re.search(pat, e):
            return code, rid

    # 8) 桶分派：按 fault_type 是否有码族判 adapter_gap / dict_gap
    has_family = any(c.startswith(("gpu.", "mtgpu.", "mlu.", "npu.", "storage.", "server.")) for c in DICT)
    # v2 删除旧"lost 疑采集通道"兜底——闭卷考试判定 lost=掉件语义（RULES_EXPR 已建族）
    # 其余：GPU/内存/硬盘/网卡族存在，机械够不着
    family_exists = {
        "GPU故障": True, "内存故障": True, "硬盘故障": True,
        "网卡故障": True, "网线故障": True, "阵列卡故障": True,
        "SSD写穿故障": True, "光模块故障": True, "电源故障": True,
    }.get(fault_type, False)
    if family_exists and has_family:
        return None, ("adapter_gap", "码族存在但机械规则未覆盖")
    return None, ("dict_gap", f"fault_type={fault_type} 无对应码族")

def main():
    src = json.load(open(MAP_IN))
    mappings = []
    buckets = {"parse_fail": [], "adapter_gap": [], "dict_gap": [], "excluded": []}
    for x in src:
        expr = x.get("expr") or ""
        if not expr.strip():
            buckets["parse_fail"].append({"strategy_id": x["id"], "reason": "空表达式", "expr": expr})
            continue
        res = classify(expr, x.get("fault_type", ""))
        if isinstance(res[0], str):
            code, rid = res
            # 硬约束 #1：只映射字典实码（防规则表手误发明码）
            if code not in DICT:
                print(f"[硬约束违规] 规则 {rid} 产出非字典码 {code}", file=sys.stderr)
                sys.exit(1)
            mappings.append({
                "strategy_id": x["id"],
                "signature": expr,
                "stable_code": code,
                "rule_id": rid,
                "adapter_version": ADAPTER_VERSION,
            })
        else:
            _, (bucket, reason) = res
            buckets[bucket].append({
                "strategy_id": x["id"], "reason": reason,
                "signature": expr, "fault_type": x.get("fault_type"),
            })

    out = {
        "adapter": "cloudbee",
        "adapter_version": ADAPTER_VERSION,
        "source": "raw/server/告警规则映射表.json（232 条，id⊆cloudbee 926 策略池）",
        "dict_baseline": f"故障字典-服务器.md（{len(DICT)} 码，含独立 GPU 时钟限制观测）",
        "counts": {
            "total": len(src), "mapped": len(mappings),
            "parse_fail": len(buckets["parse_fail"]),
            "adapter_gap": len(buckets["adapter_gap"]),
            "dict_gap": len(buckets["dict_gap"]),
            "excluded": len(buckets["excluded"]),
        },
        "mappings": mappings,
        "unmapped": buckets,
    }
    with open(OUT, "w") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    c = out["counts"]
    print(f"总 {c['total']}：mapped {c['mapped']} ({c['mapped']/c['total']:.0%}) | "
          f"parse_fail {c['parse_fail']} | adapter_gap {c['adapter_gap']} | "
          f"dict_gap {c['dict_gap']} | excluded {c['excluded']}")
    print(f"输出 → {OUT}")

if __name__ == "__main__":
    main()
