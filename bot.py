#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PC28 Y值定位 Telegram 机器人 v5.4 · Koyeb 部署版
适配 Koyeb 免费容器，支持 24/7 自动运行
"""

import asyncio, json, os, time, requests, itertools, shutil, math
from collections import Counter
from telethon import TelegramClient, events

# 配置
CONFIG_FILE = "tg_trigger_config.json"
TEMP_DATA_FILE = 'pc28_temp_trigger_data.json'
API_URL = 'http://pc28.help/api/kj.json?nbr=100'
MIN_MATCH_COUNT = 5

# 中文数字映射
CN_NUMS = ['一','二','三','四','五','六','七','八','九','十']
CN_DIGIT = {cn: i+1 for i, cn in enumerate(CN_NUMS)}
CN_DIGIT_R = {i+1: cn for i, cn in enumerate(CN_NUMS)}

DEFAULT_CONFIG = {
    "api_id": 2040,
    "api_hash": "b18441a1ff607e10a989891a5462e627",
    "phone": "+14404458780",
    "target_chats": ["__ALL__"],
    "session_file": "pc28_trigger_session",
    "min_match": 5,
    "keyword": "@CSH_28",
    "cooldown": 0,
    "prefix": "",
    "suffix": "",
    "rank_back_periods": 50
}

def load_json_safe(file):
    if os.path.exists(file):
        try:
            with open(file, 'r', encoding='utf-8') as fh:
                return json.load(fh)
        except: pass
    return []

def save_json_safe(d, file):
    with open(file, 'w', encoding='utf-8') as fh:
        json.dump(d, fh, ensure_ascii=False, indent=2)

def get_combo(s):
    s = max(0, min(27, s))
    return ("大" if s >= 14 else "小") + ("单" if s % 2 == 1 else "双")

def get_opposite(c):
    m = {"小单": "大双", "小双": "大单", "大单": "小双", "大双": "小单"}
    return m.get(c, "小单")

def load_config():
    if os.path.exists(CONFIG_FILE):
        cfg = json.load(open(CONFIG_FILE, 'r', encoding='utf-8'))
        return cfg
    return DEFAULT_CONFIG.copy()

# ---------- Y值预测核心 ----------
def get_y_values_for_set(d, y_set):
    return {div: d['sum'] % div for div in y_set}

def match_y_set(d, latest_y_dict):
    for div, rem in latest_y_dict.items():
        if d['sum'] % div != rem: return False
    return True

def predict_by_y_set(data, y_set):
    if len(data) < 10 or not y_set: return None
    latest = data[-1]
    latest_y_dict = get_y_values_for_set(latest, y_set)
    matched_indices = []
    for i in range(len(data)-1):
        if match_y_set(data[i], latest_y_dict):
            matched_indices.append(i)
    current_set = sorted(y_set, reverse=True)
    while len(matched_indices) < MIN_MATCH_COUNT and len(current_set) > 1:
        current_set.pop()
        new_y_dict = {div: latest_y_dict[div] for div in current_set}
        matched_indices = [i for i in range(len(data)-1) if match_y_set(data[i], new_y_dict)]
        if len(matched_indices) >= MIN_MATCH_COUNT: break
    if len(matched_indices) < MIN_MATCH_COUNT and current_set:
        last_div = current_set[0]
        matched_indices = [i for i in range(len(data)-1) if data[i]['sum'] % last_div == latest_y_dict[last_div]]
    next_combos = []
    for idx in matched_indices:
        if idx + 1 < len(data): next_combos.append(data[idx+1]['combo'])
    if not next_combos: return None
    combo_counts = Counter(next_combos)
    sorted_combos = combo_counts.most_common()
    double_groups = [sorted_combos[0][0]]
    if len(sorted_combos) > 1: double_groups.append(sorted_combos[1][0])
    else: double_groups.append(get_opposite(double_groups[0]))
    if double_groups[0] == double_groups[1]: double_groups[1] = get_opposite(double_groups[0])
    all_four = ["小单","小双","大单","大双"]
    if len(sorted_combos) >= 4: kill_group = sorted_combos[-1][0]
    else:
        present = set(c for c,_ in sorted_combos)
        missing = [c for c in all_four if c not in present]
        kill_group = missing[0] if missing else get_opposite(double_groups[0])
    tema_codes = tema_by_y_swap_set(data, latest, y_set)
    return kill_group, double_groups, tema_codes

def tema_by_y_swap_set(data, current, y_set):
    cur_nums = [current['a'], current['b'], current['c']]
    cur_sum = current['sum']
    candidates = set()
    max_lookback = min(200, len(data)-1)
    for y_div in y_set:
        cur_y = cur_sum % y_div
        ref = None
        for i in range(len(data)-2, max(len(data)-max_lookback, -1), -1):
            if data[i]['sum'] % y_div == cur_y:
                ref = data[i]; break
        if ref is None: continue
        ref_nums = [ref['a'], ref['b'], ref['c']]
        pos = (y_div - 1) % 3
        new_nums = cur_nums.copy()
        new_nums[pos] = ref_nums[pos]
        candidates.add(sum(new_nums) % 28)
        new_nums2 = ref_nums.copy()
        new_nums2[pos] = cur_nums[pos]
        candidates.add(sum(new_nums2) % 28)
    tema = sorted(candidates)[:4]
    while len(tema) < 4:
        base = cur_sum % 28
        for i in range(1, 28):
            v = (base + i) % 28
            if v not in tema:
                tema.append(v); break
    return tema[:4]

def search_best_kill_double(data, back_periods, min_match=5):
    all_y_divisors = [2,3,4,5,6,7]
    subsets = []
    for r in range(1, len(all_y_divisors)+1):
        subsets.extend(itertools.combinations(all_y_divisors, r))
    results = []
    for y_combo in subsets:
        y_set = set(y_combo)
        correct_kill = correct_double = total = 0
        for i in range(len(data)-back_periods, len(data)):
            test_data = data[:i]
            if len(test_data) < 10: continue
            kill, doubles, _ = predict_by_y_set(test_data, y_set)
            if kill is None: continue
            actual = data[i]; total += 1
            if actual['combo'] != kill: correct_kill += 1
            if actual['combo'] in doubles: correct_double += 1
        if total == 0: continue
        results.append((y_set, correct_kill/total, correct_double/total, correct_kill, correct_double, total))
    results.sort(key=lambda x: (x[1] + x[2]) / 2, reverse=True)
    return results

def auto_predict(data):
    if len(data) < 50:
        y_set = {3,4,5}
        result = predict_by_y_set(data, y_set)
        if result: return (*result, y_set, y_set)
        return None
    best = search_best_kill_double(data, min(50, len(data)-10))
    if not best: return None
    y_set_kd = best[0][0]
    y_set_t = best[0][0]
    kill, doubles, _ = predict_by_y_set(data, y_set_kd)
    _, _, tema = predict_by_y_set(data, y_set_t)
    if kill and doubles and tema:
        return kill, doubles, tema, y_set_kd, y_set_t
    return None

# ---------- 数据加载 ----------
def fetch_api_data():
    try:
        resp = requests.get(API_URL, timeout=15)
        data = resp.json()
        records = []
        if data.get("message") == "success" and "data" in data:
            for item in data["data"]:
                parts = item['number'].split('+')
                if len(parts) == 3:
                    a,b,c = map(int, parts)
                    s = a+b+c
                    records.append({'period': str(item['nbr']),'a':a,'b':b,'c':c,'sum':s,'combo':get_combo(s)})
            records.sort(key=lambda x: int(x['period']))
            return records
    except: pass
    return None

def load_all_data():
    api_data = load_json_safe(TEMP_DATA_FILE)
    big_file = "pc28_10000.json"
    big_data = load_json_safe(big_file) if os.path.exists(big_file) else []
    merged = {}
    for d in big_data + api_data:
        if 'period' not in d or 'a' not in d: continue
        if 'combo' not in d: d['combo'] = get_combo(d.get('sum', d['a']+d['b']+d['c']))
        merged[d['period']] = d
    return sorted(merged.values(), key=lambda x: int(x['period']))

def format_prediction_line(period, kill, doubles, tema=None, prefix="", suffix=""):
    short = str(period)[-2:]
    if tema:
        base = f"{short}.杀{kill} {doubles[0]}{doubles[1]} {'/'.join(f'{t:02d}' for t in tema)}"
    else:
        base = f"{short}.杀{kill} {doubles[0]}{doubles[1]}"
    lines = []
    if prefix: lines.append(prefix)
    lines.append(base)
    if suffix: lines.append(suffix)
    return '\n'.join(lines)

# ---------- 机器人 ----------
async def main():
    cfg = load_config()
    keyword = cfg['keyword']
    cooldown = cfg.get('cooldown', 0)
    min_match = cfg['min_match']
    rank_back_periods = cfg.get('rank_back_periods', 50)
    target_chats = cfg.get('target_chats', ['__ALL__'])

    algorithm_map = {}

    client = TelegramClient(cfg['session_file'], cfg['api_id'], cfg['api_hash'])
    await client.start(phone=cfg['phone'])
    print("✅ 机器人已登录")

    data = load_all_data()
    if len(data) < 10:
        new_data = fetch_api_data()
        if new_data:
            save_json_safe(new_data, TEMP_DATA_FILE)
            data = load_all_data()
    if len(data) < 10:
        print("❌ 数据不足，退出")
        return

    last_trigger_time = 0

    @client.on(events.NewMessage)
    async def handler(event):
        nonlocal data, last_trigger_time
        if not event.is_group: return
        if '__ALL__' not in target_chats:
            try:
                chat = await event.get_chat()
                chat_link = f"https://t.me/{chat.username}" if chat.username else None
                if chat_link not in target_chats: return
            except: return

        msg = event.message.text or ""
        now = time.time()
        if now - last_trigger_time < cooldown: return

        # 1. 基础预测
        if msg == keyword:
            last_trigger_time = now
            try:
                new_data = fetch_api_data()
                if new_data:
                    temp = load_json_safe(TEMP_DATA_FILE)
                    existing = {d['period'] for d in temp}
                    for d in new_data:
                        if d['period'] not in existing:
                            temp.append(d); existing.add(d['period'])
                    save_json_safe(temp, TEMP_DATA_FILE)
                    data = load_all_data()
                result = auto_predict(data)
                if result is None:
                    await event.reply("⚠️ 自动预测失败")
                    return
                kill, doubles, tema, _, _ = result
                latest = data[-1]
                next_period = int(latest['period']) + 1
                line = format_prediction_line(next_period, kill, doubles, tema,
                                              prefix=cfg.get('prefix',''), suffix=cfg.get('suffix',''))
                await event.reply(line)
            except Exception as e:
                print(f"预测失败: {e}")

        # 2. 胜率查询
        elif re.match(rf'^{re.escape(keyword)} \d+$', msg):
            parts = msg.split()
            try: query = int(parts[1])
            except: return
            last_trigger_time = now
            try:
                new_data = fetch_api_data()
                if new_data:
                    temp = load_json_safe(TEMP_DATA_FILE)
                    existing = {d['period'] for d in temp}
                    for d in new_data:
                        if d['period'] not in existing:
                            temp.append(d); existing.add(d['period'])
                    save_json_safe(temp, TEMP_DATA_FILE)
                    data = load_all_data()
                total = len(data)
                if total < 10:
                    await event.reply("⚠️ 数据不足")
                    return
                first_idx = max(10, total - query)
                actual = total - first_idx
                y_set = {3,4,5}
                correct_kill = correct_double = 0
                for i in range(first_idx, total):
                    test_data = data[:i]
                    if len(test_data) < 10: continue
                    res = predict_by_y_set(test_data, y_set)
                    if res is None: continue
                    kill, doubles, _ = res
                    if data[i]['combo'] != kill: correct_kill += 1
                    if data[i]['combo'] in doubles: correct_double += 1
                msg = f"查询{data[first_idx]['period']}期～{data[-1]['period']}期\n"
                msg += f"杀组{correct_kill/actual*100:.0f}%（{correct_kill}/{actual}）\n"
                msg += f"双组{correct_double/actual*100:.0f}%（{correct_double}/{actual}）"
                await event.reply(msg)
            except Exception as e:
                print(f"胜率失败: {e}")

        # 3. 算法排行榜
        elif re.match(rf'^{re.escape(keyword)} [一二三四五六七八九十]$', msg):
            parts = msg.split()
            cn = parts[1]
            N = CN_DIGIT.get(cn, 5)
            last_trigger_time = now
            try:
                new_data = fetch_api_data()
                if new_data:
                    temp = load_json_safe(TEMP_DATA_FILE)
                    existing = {d['period'] for d in temp}
                    for d in new_data:
                        if d['period'] not in existing:
                            temp.append(d); existing.add(d['period'])
                    save_json_safe(temp, TEMP_DATA_FILE)
                    data = load_all_data()
                if len(data) < 20:
                    await event.reply("⚠️ 数据不足")
                    return
                back = min(rank_back_periods, len(data)-10)
                results = search_best_kill_double(data, back, min_match)
                topN = results[:N]
                lines = []
                for i, (y_set, kr, dr, kh, dh, tot) in enumerate(topN, 1):
                    algo_name = f"算法{CN_DIGIT_R.get(i, i)}"
                    exp = (kr + dr) / 2
                    lines.append(f"{algo_name}：杀：杀{kr*100:.0f}%（{kh}/{tot}）双{dr*100:.0f}%（{dh}/{tot}）期望值{exp*100:.0f}%")
                sent = await event.reply('\n'.join(lines))
                algorithm_map[(event.chat_id, sent.id)] = [ys for ys,_,_,_,_,_ in topN]
            except Exception as e:
                print(f"排行榜失败: {e}")

        # 4. 引用预测
        elif event.message.reply_to_msg_id:
            key = (event.chat_id, event.message.reply_to_msg_id)
            if key in algorithm_map:
                algo_list = algorithm_map[key]
                m = re.match(r'^算法([一二三四五六七八九十])$', msg.strip())
                if m:
                    idx = CN_DIGIT.get(m.group(1), 0)
                    if 1 <= idx <= len(algo_list):
                        y_set = algo_list[idx-1]
                        kill, doubles, tema = predict_by_y_set(data, y_set)
                        if kill and doubles and tema:
                            latest = data[-1]
                            next_period = int(latest['period']) + 1
                            line = format_prediction_line(next_period, kill, doubles, tema,
                                                          prefix=cfg.get('prefix',''), suffix=cfg.get('suffix',''))
                            await event.reply(line)
                        else:
                            await event.reply("⚠️ 该算法无法预测")

    print("🟢 开始监听...")
    await client.run_until_disconnected()

if __name__ == '__main__':
    asyncio.run(main())