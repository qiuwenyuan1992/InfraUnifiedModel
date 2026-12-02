#!/usr/bin/env python3
"""netops adapter（机械版 v2）：312 条网络策略 → alert_mappings。

signature 源：strategyName（语义在策略名——表达式 path 全空、event 空，2026-11-23 摸底定性）。
规则依据：故障字典-网络.md 观测面列（其中直接引用策略名原文）+ §挖掘判定记录的排除规则。

三桶 unmapped + excluded（字典 §挖掘判定记录 明确排除类）：
  parse_fail    无策略名
  adapter_gap   码族在但名字变体机械够不着（需 LLM/业务判别——闭卷考试靶子）
  dict_gap      字典无对应码
  excluded      字典 §挖掘判定记录 排除：测试/自监控策略、纯采集类（不进编码，非故障语义）

硬约束：mapped 码必须 ∈ 网络字典表行（违规即报错退出）；全量带 adapter_version。
用法：python3 netops_adapter.py
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
KG = os.path.dirname(HERE)
POOL = os.path.join(KG, "raw/network/netops_strategies.json")
DICT_MD = os.path.join(KG, "故障字典-网络.md")
OUT = os.path.join(KG, "raw/network/alert_mappings.json")

ADAPTER_VERSION = "netops-mechanical-v2:2026-12-01"


def load_dict_codes():
    txt = open(DICT_MD).read()
    return set(re.findall(r"^\|\s*`([a-z0-9_.]+)`", txt, re.M))


DICT = load_dict_codes()


def core(n):
    """归一化：剥【对象标签】/【升级-重复】/【区域】/端口组-/A档- 前缀（均为对象变体，进实例属性——字典 §挖掘判定记录）。"""
    s = n
    s = re.sub(r"^【升级-重复】", "", s)          # 升级链归并基础策略（字典 §挖掘判定记录·告警升级链）
    s = re.sub(r"^\[[^\]]*\]", "", s)              # [托管区]/[专线接入区] 区域前缀
    s = re.sub(r"^【[^】]*】", "", s)                # 【故障】/【CDN\/PCDN】等对象标签
    s = re.sub(r"^(端口组|A[13579])-?", "", s)     # 端口组-/A5- 组播前缀（对象层级变体）
    return s.strip()


# 规则表：按特异性降序，首个命中即用。（rule_id, regex, stable_code）
# 前缀排除：raw 名上判（测试/自监控/告警通道测试——字典 §挖掘判定记录 不进编码）
EXCL_PRE = [
    ("excl-test", r"^【测试】|^告警通道测试|测试$"),
    ("excl-selfmon", r"^【自监控"),
]

# 后置排除：映射规则之后才判（采集类——毫秒/10s 已先命中 burst，字典 net.traffic.burst 行）
EXCL_POST = [
    ("excl-collect", r"采集"),
    # 专线观察类（2026-12-01 拍板不建码）：纯电路命名/接口流量观测——无阈值/无故障语义词，
    # 考试判"疑观察/基线策略"。必须在 RULES 之后——真故障名（中断/丢包/超限）仍先命中映射规则
    ("excl-line-observe", r"专线$|专线接口流量|专线队列流量"),
]

RULES = [
    # 波分族（net.wdm.*，字典 §八）
    ("wdm-line", r"波分线路故障", "net.wdm.line.fault"),
    ("wdm-switch", r"波分倒换故障", "net.wdm.switch.fault"),
    ("wdm-hw", r"波分硬件故障", "net.wdm.hw.fault"),
    ("wdm-port", r"波分端口故障", "net.wdm.port.fault"),
    ("wdm-svc", r"波分业务告警", "net.wdm.service.alarm"),
    ("wdm-other", r"波分其他告警", "net.wdm.other"),
    # syslog 兜底（字典 §九）
    ("syslog-severe", r"SYSLOG", "net.syslog.severe"),
    # 突发采集族（字典 net.traffic.burst 行——毫秒/10s 采集 = burst 观测面）
    ("burst-ms", r"毫秒采集", "net.traffic.burst"),
    ("burst-10s", r"10s采集", "net.traffic.burst"),
    # 突增（闭卷考试 2026-12-01 确认 3 条：重要出口突增/-30%/端口组变体——名字无阈值词，overrun 规则够不着）
    ("burst-surge", r"突增", "net.traffic.burst"),
    # 探活族（字典 §七——带内/带外分派；无标记探活=歧义）
    ("ping-inband", r"探活.*\[?带内\]?|\[带内\]", "net.ping.inband.fail"),
    ("ping-outband", r"探活.*\[?带外\]?|\[带外\]", "net.ping.outband.fail"),
    # 质量指标族（字典 §六）
    ("pkg-conservation", r"包守恒", "net.pkg.conservation"),
    # 陡降（含"徒降"错别字变体——池内实证）
    ("traffic-sudden-drop", r"陡降|徒降", "net.traffic.sudden_drop"),
    ("traffic-zero", r"掉零|掉0", "net.traffic.zero"),
    ("traffic-sudden-drop", r"环比", "net.traffic.sudden_drop"),
    ("traffic-loss", r"专线.*丢包", "net.traffic.loss"),
    ("traffic-latency", r"专线.*延迟", "net.traffic.latency"),
    # 专线中断（net.line.probe.fail，字典 §七）
    ("line-probe", r"专线.*中断", "net.line.probe.fail"),
    # 内存族（字典 net.device.mem.high 观测面原文：默认超过80%/高阈值90%——裸名即内存）
    ("mem-default", r"^默认超过80%", "net.device.mem.high"),
    ("mem-high", r"^高阈值90%", "net.device.mem.high"),
    ("mem", r"内存", "net.device.mem.high"),
    ("cpu", r"CPU", "net.device.cpu.high"),
    # 流量超限族（字典 net.traffic.overrun 行——对象维度/方向/阈值词进实例属性；N分钟采样族/出口带宽族/专线阈值族）
    ("overrun-window", r"^[0-9]+分钟-", "net.traffic.overrun"),
    ("overrun-egress", r"出口.*(75%|80%|85%|90%|95%|98%|[0-9]+[GM]|超|带宽|告警)", "net.traffic.overrun"),
    ("overrun-line", r"(专线|上云).*(75%|80%|85%|90%|95%|98%|[0-9]+[GM]|超[0-9]|限速|高静态阈值|高阈值)", "net.traffic.overrun"),
    ("overrun-generic", r"超限|限速|IN-80%|OUT-80%", "net.traffic.overrun"),
    ("overrun-objpct", r"超(75|80|85|9[05])%", "net.traffic.overrun"),
    # 端口族（字典 §二）
    ("port-crc", r"CRC", "net.port.crc_error"),
    ("port-flap", r"FLAP", "net.port.flapping"),
    ("port-drop", r"端口drop|drop出方向", "net.port.drop"),
    ("port-qdrop", r"队列.*DROP|队列DROP", "net.port.queue_drop"),
    ("port-qos", r"QOS", "net.port.qos_drop"),
    ("port-up", r"端口UP", "net.port.up"),
    ("port-down", r"端口DOWN|端口状态异常|端口异常", "net.port.down"),
    # 协议族（字典 §三）
    # 完整匹配：邻居数下降、恢复通知或仅有协议族名称，都不是单个会话中断。
    ("bgp-peer-down", r"^(?:设备)?BGP[\s_-]*(?:邻居|对等体|会话|peer|session)[\s_-]*(?:down|中断|断开)(?:告警)?$", "net.protocol.bgp.peer_down"),
    ("ospf", r"OSPF", "net.protocol.ospf.peer_down"),
    ("isis", r"ISIS", "net.protocol.isis.peer_down"),
    ("bfd", r"BFD", "net.protocol.bfd.down"),
    ("stp", r"STP", "net.protocol.stp.fault"),
    ("mlag", r"M-?LAG", "net.protocol.mlag.fault"),
    ("stack", r"堆叠", "net.protocol.stack.fault"),
    ("route", r"路由表异常", "net.protocol.route.fault"),
    ("multicast", r"组播", "net.protocol.multicast.fault"),
    ("ip-conflict", r"地址冲突", "net.protocol.ip.conflict"),
    ("clock", r"时钟异常", "net.protocol.clock.fault"),
    # 设备硬件族（字典 §一）
    ("card-reset", r"板卡重启", "net.device.card.reset"),
    ("card-fault", r"板卡异常", "net.device.card.fault"),
    ("engine-sw", r"主控板切换", "net.device.engine.switchover"),
    ("psu", r"电源异常", "net.device.psu.fault"),
    ("fan", r"风扇", "net.device.fan.fault"),
    ("thermal", r"温度", "net.device.thermal.alarm"),
    ("ecc", r"ECC", "net.device.ecc.error"),
    ("hw-resource", r"硬件资源", "net.device.hw_resource.fault"),
    ("optical", r"光模块", "net.optical.perf.degrade"),
    ("ber", r"误码率", "net.device.ber.abnormal"),
    # 设备系统族（字典 §四）
    ("process", r"进程", "net.device.process.fault"),
    ("nat", r"NAT", "net.device.nat.fault"),
    ("snmp", r"SNMP", "net.device.snmp.fault"),
    ("config", r"配置异常", "net.device.config.fault"),
    ("acl", r"ACL", "net.device.acl.exhausted"),
    ("mac-table", r"MAC地址表", "net.device.mac_table.fault"),
    ("loginscan", r"登陆扫描", "net.device.loginscan"),
    ("sys-fault", r"系统异常", "net.device.system.fault"),
    # 防火墙/VPN/安全（字典 §五）
    ("fw-ha", r"防火墙.*HA|HA状态", "net.fw.ha.fault"),
    ("fw-tunnel", r"防火墙隧道|隧道", "net.fw.tunnel.fault"),
    ("fw-session", r"会话数超|总会话数", "net.fw.session.exhausted"),
    ("fw-conc", r"新建会话", "net.fw.concurrency.high"),
    ("vpn", r"VPN", "net.vpn.state.fault"),
    ("attack", r"攻击", "net.security.attack"),
    # NQA 检测器自身（字典 §九）
    ("nqa", r"NQA检测", "net.nqa.fault"),
]


def classify(name):
    """返回 (rule_id, code)；code=None 表示 excluded；全不中 → (None, None)。"""
    # 前缀排除（【测试】/【自监控】等）在 raw 名上先行——core 会剥掉这些前缀
    for rid, pat in EXCL_PRE:
        if re.search(pat, name):
            return rid, None
    c = core(name)
    for rid, pat, code in RULES:
        if code is not None and re.search(pat, c, re.I):
            return rid, code
        # 采集类排除必须在映射规则之后（毫秒/10s 采集先命中 burst——字典 net.traffic.burst 行）
    for rid, pat in EXCL_POST:
        if re.search(pat, c, re.I):
            return rid, None
    return None, None


def main():
    pool = json.load(open(POOL))
    mappings, buckets = [], {"parse_fail": [], "adapter_gap": [], "dict_gap": [], "excluded": []}
    for r in pool:
        name = (r.get("strategyName") or "").strip()
        if not name:
            buckets["parse_fail"].append({"strategy_id": r["id"], "reason": "空策略名"})
            continue
        rid, code = classify(name)
        if code is None and rid:  # excluded（测试/自监控/采集）
            buckets["excluded"].append({"strategy_id": r["id"], "signature": name, "reason": rid})
        elif code:
            if code not in DICT:  # 硬约束：不得发明码
                print(f"[硬约束违规] 规则 {rid} 产出非字典码 {code}", file=sys.stderr)
                sys.exit(1)
            mappings.append({
                "strategy_id": r["id"], "signature": name,
                "stable_code": code, "rule_id": rid, "adapter_version": ADAPTER_VERSION,
            })
        else:
            # 未命中：字典由本池压缩而来，缺码概率低——机械够不着的进 adapter_gap
            buckets["adapter_gap"].append({
                "strategy_id": r["id"], "signature": name,
                "reason": ("待判别：策略未明确单个 BGP 邻居会话离开 Established"
                           if "bgp" in name.lower() else "无机械规则命中"), "fault_type": None,
            })

    out = {
        "adapter": "netops",
        "adapter_version": ADAPTER_VERSION,
        "source": "raw/network/netops_strategies.json（312 条，2026-11-30 重抓对账批次一致）",
        "dict_baseline": "故障字典-网络.md（66 码，2026-11-23 对账）",
        "counts": {
            "total": len(pool), "mapped": len(mappings),
            "parse_fail": len(buckets["parse_fail"]), "adapter_gap": len(buckets["adapter_gap"]),
            "dict_gap": len(buckets["dict_gap"]), "excluded": len(buckets["excluded"]),
        },
        "mappings": mappings,
        "unmapped": buckets,
    }
    json.dump(out, open(OUT, "w"), ensure_ascii=False, indent=1)
    c = out["counts"]
    print(f"总 {c['total']}：mapped {c['mapped']} ({c['mapped']/c['total']:.0%}) | "
          f"parse_fail {c['parse_fail']} | adapter_gap {c['adapter_gap']} | "
          f"dict_gap {c['dict_gap']} | excluded {c['excluded']}")
    print(f"输出 → {OUT}")


if __name__ == "__main__":
    main()
