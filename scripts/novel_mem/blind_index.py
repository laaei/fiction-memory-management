"""Pure-reader-canon text indexing for reader-audit packs.

Only processes already-loaded canon prose and target drafts. Never reads outlines,
world settings, chapter cards, character files, ledgers or summaries.
"""
from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

from .constants import TERM_CANDIDATE_STOPWORDS, TERM_EXPLAIN_CUE_RE, _COINED_BOUNDARY_CHARS

_SURNAMES = (
    '王李张刘陈杨黄赵吴周徐孙马朱胡郭何高林罗郑梁谢宋唐许韩冯邓曹彭曾萧田董袁潘蒋蔡余杜叶程苏魏吕丁任沈姚卢姜'
    '崔钟谭陆汪范金石廖贾夏韦付方白邹孟熊秦邱江尹薛闫段雷侯龙陶贺顾毛郝龚邵万钱严覃武戴莫孔向汤温康施文牛樊葛'
    '邢安齐易乔伍庞颜倪庄聂章鲁岳翟殷詹申关兰焦俞左柳甘祝包宁尚符舒阮柯纪梅童凌毕单季裴霍涂成苗谷盛翁冉骆蓝路'
    '游辛靳卫晋褚卫韩魏陶姜戚谢邹喻柏窦章云苏潘葛奚范彭郎鲁韦昌马苗凤花方俞任袁柳鲍史唐费廉岑薛雷贺倪汤滕殷罗'
    '毕郝邬安常乐于时傅皮卞齐康伍余元卜顾孟平黄穆尹姚邵汪祁毛狄米贝明臧计伏成谈茅屈项祝杜闵席季麻强路娄危童颜'
    '梅盛刁钟骆夏樊胡凌虞万支柯管经房裘缪干解应宗丁宣邓郁单杭洪包诸左石崔吉龚程邢裴陆荣翁荀惠甄曲封储靳松井段'
    '富巫乌巴弓牧隗山谷车侯全郗班仰秋仲伊宫宁仇栾暴甘厉戎祖武景詹束幸司韶黎蓟薄印宿蒲从鄂索咸籍赖卓蔺屠蒙池乔'
    '阴胥能苍双闻莘党翟贡劳姬申扶堵冉宰郦雍桑桂濮牛寿通边扈燕冀浦农别庄晏柴瞿阎充慕连茹习宦艾鱼容古慎戈廖庾终'
    '暨居衡步都耿满弘匡国文寇广禄阙东欧殳沃利蔚越隆师巩聂晁敖融冷辛阚那简饶曾沙养鞠须丰巢关相查后荆红竺权盖益'
)
_NAME_PREFIX_RE = re.compile(
    r'(?:欧阳|司马|诸葛|上官|慕容|司徒|老|[' + _SURNAMES + r'])[\u4e00-\u9fff]{1,2}'
)
_SPEECH_AFTER = r'(?:说|道|问|答|喊|笑道|点头|摇头|皱眉|沉声|低声|开口|接话|摆手|抬手|叹道|骂道)'
_SPEECH_AFTER_RE = re.compile(_SPEECH_AFTER)

_CUT_CHARS = set(_COINED_BOUNDARY_CHARS) | set(
    '以说道问喊答看听闻想见知觉测量运催凝聚压缩拉撕缠包裹闪旋转震动颤抖凑挤抢迈踏踩跨爬跌摔按压抵顶撑托捧端举'
    '挥扫划切削扎戳拧扭掰折弯绷松软晃摆撇咧抿咬嚼咽吐吹吸呼喘吼叫骂翻开可请朝往'
)
_CUT_RE = re.compile('[' + re.escape(''.join(_CUT_CHARS)) + ']')
_LEFT_TRIM = _CUT_CHARS | set('瓶支管盒包袋箱块枚颗粒滴杯壶桶罐微轻')
_BAD_TAIL = set(_COINED_BOUNDARY_CHARS) | set('说道问喊答冷笑语声眉眼手足肩背腰腿心口脸颜色调强弱快慢大小凑挤抢看走站脚指笔数高拳路')
_NAME_VALID_TAIL = r'(?:[说问道答喊][：:，,]|：“|放下|抬眼|点头|摇头|皱眉)'
_NAME_INF_BAD = set('改走抢看想听做拿吃喝来往去回碰打砸劈砍推拉扯按捏摸抱踢跳站坐躺哭笑怒喊叫问答应是不没都很再又也就的和了着')
_FUNC_BAD = set('的了着是在和有也都又不没被把让')
_ZERO_FUNC_BAD = set('的了着是在和有也都又不没被把让就就请得接近站考回未他我你您这那哪谁还能会要便')
_EXPLAIN_STRICT_RE = re.compile(r'就是|指的是?|叫做|称为|所谓|也就是|简单说|说白了|相当于|用来|专门用来|作用是')
_ZERO_BREAK_CHARS = set('进入去来到出请拿摸掏倒灌喝吞服吃用买卖换借穿带背扛抱瓶盒罐包支管袋枚颗把被让往向从跟和与')

_COMMON_STOP = TERM_CANDIDATE_STOPWORDS | set(
    '今天 明天 昨天 今晚 昨晚 现在 时候 地方 东西 事情 问题 样子 声音 眼睛 手里 身上 心里 面前 身后 旁边 上面 下面 '
    '里面 外面 自己 别人 大家 我们 你们 他们 她们 这个 那个 这些 那些 什么 怎么 为什么 没有 不是 就是 一个 两个 三个 '
    '一下 有点 有些 已经 正在 还是 或者 因为 所以 如果 虽然 但是 可是 然后 接着 突然 忽然 终于 立刻 马上 直接 全部 '
    '整个 一样 这样 那样 这么 那么 知道 明白 觉得 感觉 看到 听见 想到 说话 开口 回答 点头 摇头 过来 过去 出来 进去 '
    '起来 下去 上来 回来 看去 抬头 低头 转身 走回 停下 站在 坐在 看着 听着 说着 笑了 问道 喊了 一声 一步 一人 两人 '
    '三人 众人 人群 没人 有人 每个人 所有人 个人 人家 名字 数字 小时 分钟 屏幕 大屏 指尖 胳膊 手指 轻轻 曲线 反应 '
    '恢复 两行 一行 遍地 这话 两个字 三个字 什么事 什么话 时候 方法 办法 用法'.split()
)

_DOMAIN_LEXICON = tuple(
    '规则 规矩 积分 净胜 比分 名次 排名 总榜 榜单 轮次 赛制 名额 资格 附加 抽签 直通 种子 门票 循环 淘汰 正赛 预赛 '
    '复试 分数线 休战 停赛 禁赛 静养 复评 医嘱 处方 诊断 复查 伤势 旧伤 内伤 负荷 平台期 配额 理疗 修炼舱 预检舱 '
    '提取液 星元 星兽 气血 境界 初期 中期 后期 圆满 极境 突破 保底 弃权 扣分 加分 满分 及格 封印 禁制 契约 押金 '
    '违约金 档案 处罚 纪律 标准流程 低强度 肌电 保送 联赛 强度'.split()
)
_SUFFIXES = '液剂丹膏丸粉浆髓晶胶符诀甲铠舱池榜令线额制赛功法阵印链诀表册卡'
_SUF_RE = re.compile(r'[\u4e00-\u9fff]{2,10}[' + _SUFFIXES + r']')
_AFFINITY_RE = re.compile(r'[\u4e00-\u9fff]{2,5}亲和')
_BOOK_QUOTE_RE = re.compile(r'《([^》\n]{2,20})》|「([^」\n]{2,12})」|【([^】\n]{2,12})】')
_SEG_RE = re.compile(r'[\u4e00-\u9fff]+')

_DATE_RES = (
    re.compile(r'(?:星历)?\d{2,}年\d{1,2}月\d{1,2}[日号]?'),
    re.compile(r'星历\d{1,2}月\d{1,2}[日号]?'),
    re.compile(r'\d{1,2}月\d{1,2}[日号]?'),
    re.compile(r'[一二三四五六七八九十]{1,3}月(?:初[一二三四五六七八九十]{1,3}|[一二三四五六七八九十]{1,3}日?)?'),
    re.compile(r'(?:周|星期)[一二三四五六日天]'),
)
_REL_TIME_RE = re.compile(r'(?:次日|翌日|当晚|当夜|昨夜|昨晚|今夜|今晚|明早|明天|昨天|前天|当天|\d+天后|\d+日后|[一二三四五六七八九十]+天后)')
_NUM_UNIT_RE = re.compile(r'(?:\d+(?:\.\d+)?|[一二三四五六七八九十百千万两]+)\s*(?:%|％|吨|米/秒|米|秒|分|点|成|轮|局|场|天|日|小时|分钟|名|位|倍|块|次)')
_RULE_RE = re.compile(
    r'规则|规矩|规定|必须|只能|只准|不准|不能|禁止|严禁|不得|名额|积分|净胜|比分|排名|总榜|前[一二三四五六七八九十\d]+|'
    r'轮次|循环|淘汰赛|直通|种子|附加|抽签|休战|停赛|禁赛|静养|复评|医嘱|标准流程|上限|下限|分数线|及格线|绿线|红线|'
    r'截止|期限|配额|豁免|资格|弃权|扣分|加分'
)
_STATE_RE = re.compile(
    r'受伤|伤势|旧伤|内伤|恢复|愈合|诊断|突破|晋级|淘汰|弃权|答应|约定|承诺|条件|借给|身份|关系|朋友|队友|对手|认识|'
    r'知道|告诉|听说|决定|命令|宣布|处罚|档案|退役|训练簿'
)
_CH_TITLE_PREFIX_RE = re.compile(r'^第[0-9一二三四五六七八九十百千万零两]+章\s*')


def clean_title(raw: str, num: int) -> str:
    t = _CH_TITLE_PREFIX_RE.sub('', raw.lstrip('#').strip()).strip()
    return t or raw.lstrip('#').strip() or f'第{num}章'


def date_tags(lines: list[str]) -> list[str]:
    body = lines[1:] if lines and lines[0].startswith('#') else lines
    scan_pool = body[:12] if len(body) >= 12 else body
    tags: list[str] = []
    for rx in _DATE_RES:
        for line in scan_pool:
            for m in rx.finditer(line):
                s = m.group(0)
                if not any(s in t or t in s for t in tags):
                    tags.append(s)
                if len(tags) >= 2:
                    break
            if len(tags) >= 2:
                break
        if len(tags) >= 2:
            break
    if not tags:
        for line in body:
            found = next((m for rx in _DATE_RES if (m := rx.search(line))), None)
            if found:
                tags.append(found.group(0))
                break
    for line in body[:8]:
        m = _REL_TIME_RE.search(line)
        if m and m.group(0) not in tags:
            tags.append(m.group(0))
            break
    return tags[:3]


def clip_quote(line: str, focus: str = '', limit: int = 78) -> str:
    s = line.strip()
    if len(s) <= limit:
        return s
    pos = s.find(focus) if focus else -1
    if pos < 0:
        m = _NUM_UNIT_RE.search(s) or _RULE_RE.search(s)
        pos = m.start() if m else 0
    start = max(0, pos - max(8, limit // 2 - len(focus) // 2))
    end = min(len(s), start + limit)
    start = max(0, end - limit)
    return ('…' if start > 0 else '') + s[start:end] + ('…' if end < len(s) else '')


@lru_cache(maxsize=64)
def _focus_union_re(words: tuple[str, ...]) -> re.Pattern[str]:
    return re.compile('|'.join(re.escape(w) for w in sorted(words, key=len, reverse=True)))


def _signal_score(line: str, focus_set: set[str]) -> int:
    nums = min(3, len(_NUM_UNIT_RE.findall(line)))
    rules = min(4, len(_RULE_RE.findall(line)))
    states = min(3, len(_STATE_RE.findall(line)))
    co = min(4, len(_focus_union_re(tuple(sorted(focus_set))).findall(line))) if focus_set else 0
    score = nums * 3 + rules * 2 + states * 2 + co * 2
    if TERM_EXPLAIN_CUE_RE.search(line):
        score += 3
    if 24 <= len(line) <= 95:
        score += 2
    elif len(line) < 12:
        score -= 2
    return score


def _add_candidate(weights: dict[str, float], cats: dict[str, str], word: str, weight: float, cat: str) -> None:
    w = word.strip()
    while len(w) > 2 and w[0] in _LEFT_TRIM:
        w = w[1:]
    if len(w) < 2 or len(w) > 12 or w in _COMMON_STOP:
        return
    if w[-1] in _BAD_TAIL and cat not in ('name', 'lexicon', 'quote') and not (cat == 'suffix' and w.endswith('亲和')):
        return
    weights[w] = max(weights.get(w, 0.0), weight)
    cats.setdefault(w, cat)


def _collect_names(draft_text: str, all_prior: str) -> list[str]:
    found: list[str] = []
    raw_cands = dict.fromkeys(m.group(0) for m in _NAME_PREFIX_RE.finditer(draft_text))
    for w in raw_cands:
        if w[-1] in _BAD_TAIL or w in _COMMON_STOP or (set(w[1:]) & _NAME_INF_BAD):
            continue
        if re.match(r'^高[一二三]$', w):
            continue
        ctx_prior = re.search(re.escape(w) + _NAME_VALID_TAIL, all_prior) if w in all_prior else None
        if ctx_prior or re.search(re.escape(w) + _NAME_VALID_TAIL, draft_text) or w.endswith(('教官', '医生', '老师', '教练')):
            if w not in found:
                found.append(w)
    return found


def discover_anchors(target_chapters: list[dict[str, Any]], prior_chapters: list[dict[str, Any]], max_anchors: int = 110) -> dict[str, Any]:
    draft_text = '\n'.join(line for t in target_chapters for line in t['lines'][1:])
    prior_texts = {ch['num']: ch['text'] for ch in prior_chapters}
    all_prior = '\n'.join(prior_texts.values())
    weights: dict[str, float] = {}
    cats: dict[str, str] = {}
    person_names = _collect_names(draft_text, all_prior)
    for name in person_names:
        _add_candidate(weights, cats, name, 5.0, 'name')
    for groups in _BOOK_QUOTE_RE.findall(draft_text):
        for g in groups:
            if g:
                _add_candidate(weights, cats, g, 4.5, 'quote')
    for m in _SUF_RE.finditer(draft_text):
        _add_candidate(weights, cats, m.group(0), 4.0, 'suffix')
    for m in _AFFINITY_RE.finditer(draft_text):
        aff = re.split('[的里]', m.group(0))[-1]
        if aff.startswith('人') and len(aff) > 3:
            aff = aff[1:]
        _add_candidate(weights, cats, aff, 4.6, 'suffix')
    for word in _DOMAIN_LEXICON:
        if word in draft_text:
            _add_candidate(weights, cats, word, 3.8, 'lexicon')
    for seg in _SEG_RE.findall(draft_text):
        for piece in _CUT_RE.split(seg):
            if 2 <= len(piece) <= 8:
                _add_candidate(weights, cats, piece, 3.2 if len(piece) >= 3 else 2.5, 'run')
    scored: list[tuple[float, str, str]] = []
    for w, base in weights.items():
        if w not in all_prior:
            continue
        dc = min(draft_text.count(w), 6)
        cc = sum(1 for t in prior_texts.values() if w in t)
        score = base * (1 + 0.35 * dc) + min(len(w), 6) * 0.5 - min(8.0, cc * 0.03)
        scored.append((score, w, cats[w]))
    scored.sort(key=lambda x: (-x[0], x[1]))
    kept: list[tuple[float, str]] = []
    for score, w, cat in scored:
        if cat == 'run' and any(w in prev for _, prev in kept):
            continue
        kept.append((score, w))
        if len(kept) >= max_anchors:
            break
    zmap: dict[str, float] = {}
    for w, base in weights.items():
        if w in all_prior:
            continue
        cat = cats[w]
        if cat in ('name', 'quote', 'lexicon') and len(w) <= 10:
            zmap[w] = max(zmap.get(w, 0.0), base + min(len(w), 8) * 0.2)
        elif cat == 'suffix' and 2 <= len(w) <= 11:
            pos = max((w.rfind(ch) for ch in _ZERO_BREAK_CHARS), default=-1)
            zw = w[pos + 1:] if 0 <= pos < len(w) - 2 else w
            bad = _ZERO_FUNC_BAD - {'和'} if zw.endswith('亲和') else _ZERO_FUNC_BAD
            if (2 <= len(zw) <= 8 and not (set(zw) & bad) and '月' not in zw and '日' not in zw
                    and not any(p in zw for p in person_names)):
                zmap[zw] = max(zmap.get(zw, 0.0), base + min(len(zw), 6) * 0.3)
    zero = sorted(((sc, w) for w, sc in zmap.items()), key=lambda x: (-x[0], x[1]))
    zero_words: list[str] = []
    for _, w in zero:
        if any(w != z and w in z for z in zero_words) and len(w) <= 5:
            continue
        zero_words.append(w)
        if len(zero_words) >= 24:
            break
    return {'matched': [w for _, w in kept], 'zero_hit': zero_words}


_PRE_CUE_RE = re.compile(r'\d|[一二三四五六七八九十]|规则|规矩|必须|只能|不准|不能|禁止|医嘱|停赛|休战|复评|积分|净胜|名次|总榜|配额|答应|约定|身份|受伤')


def _anchor_hits(prior_chapters: list[dict[str, Any]], anchor: str, focus_set: set[str]) -> list[dict[str, Any]]:
    raw: list[dict[str, Any]] = []
    for ch in prior_chapters:
        if anchor not in ch['text']:
            continue
        for idx, line in enumerate(ch['lines'], 1):
            if idx == 1 and line.startswith('#'):
                continue
            if anchor in line:
                raw.append({'num': ch['num'], 'idx': idx, 'line': line, 'score': 0})
    pool = [h for h in raw[1:-1] if _PRE_CUE_RE.search(h['line'])]
    if len(pool) > 120:
        pool = pool[:60] + pool[-60:]
    for h in pool:
        h['score'] = _signal_score(h['line'], focus_set)
    return raw


def _format_pair_row(anchor: str, hits_out: list[dict[str, Any]], ch_map: dict[int, dict[str, Any]], recent_cnt: int) -> str:
    first, last = hits_out[0], hits_out[-1]
    ch_cnt = len({h['num'] for h in hits_out})
    stat = f'{ch_cnt}章{len(hits_out)}次' + (f'，另最近全文{recent_cnt}段' if recent_cnt else '')
    fq = clip_quote(first['line'], anchor, 52)
    if (first['num'], first['idx']) == (last['num'], last['idx']):
        row = f'- 「{anchor}」（{stat}）第{first["num"]}章[段{first["idx"]}]：{fq}'
    else:
        lq = clip_quote(last['line'], anchor, 52)
        row = f'- 「{anchor}」（{stat}）首 第{first["num"]}章[段{first["idx"]}]：{fq}｜末 第{last["num"]}章[段{last["idx"]}]：{lq}'
    nlines = ch_map[first['num']]['lines']
    if first['idx'] < len(nlines):
        nxt = nlines[first['idx']]
        if anchor in nxt and _EXPLAIN_STRICT_RE.search(nxt):
            row += f'｜相邻解释 [段{first["idx"] + 1}]：{clip_quote(nxt, anchor, 56)}'
    return row


def build_evidence_rows(prior_chapters: list[dict[str, Any]], recent_set: set[int], anchors: list[str]) -> dict[str, Any]:
    ch_map = {ch['num']: ch for ch in prior_chapters}
    focus_set = set(anchors[:40])
    overview: list[str] = []
    detail_pool: list[tuple[int, int, int, str]] = []
    recent_only: list[str] = []
    used_detail_locs: set[tuple[int, int]] = set()
    for rank, anchor in enumerate(anchors):
        hits = _anchor_hits(prior_chapters, anchor, focus_set)
        out_hits = [h for h in hits if h['num'] not in recent_set]
        recent_cnt = len(hits) - len(out_hits)
        if not out_hits:
            if recent_cnt:
                recent_only.append(anchor)
            continue
        overview.append(_format_pair_row(anchor, out_hits, ch_map, recent_cnt))
        used = {(out_hits[0]['num'], out_hits[0]['idx']), (out_hits[-1]['num'], out_hits[-1]['idx']), *used_detail_locs}
        mid = [h for h in out_hits if (h['num'], h['idx']) not in used and h['score'] >= 4]
        mid.sort(key=lambda h: (-h['score'], -h['num']))
        picked: list[dict[str, Any]] = []
        for h in mid:
            if len(picked) >= 2:
                break
            if all(h['num'] != p['num'] or h['score'] > p['score'] + 6 for p in picked):
                picked.append(h)
                used_detail_locs.add((h['num'], h['idx']))
        for rnd, h in enumerate(picked):
            q = clip_quote(h['line'], anchor, 86)
            line_out = f'- 「{anchor}」第{h["num"]}章[段{h["idx"]}]：{q}'
            detail_pool.append((rnd, rank, -h['score'], line_out))
    detail_pool.sort(key=lambda x: (x[0], x[1], x[2]))
    return {
        'overview': overview,
        'details': [x[3] for x in detail_pool],
        'recent_only': recent_only,
    }


def build_chapter_digests(prior_chapters: list[dict[str, Any]], earlier_nums: list[int], top_anchors: list[str]) -> list[tuple[int, int, str]]:
    focus_set = set(top_anchors[:40])
    ch_map = {ch['num']: ch for ch in prior_chapters}
    rows: list[tuple[int, int, str]] = []
    for n in earlier_nums:
        ch = ch_map[n]
        tags = date_tags(ch['lines'])
        date_s = '/'.join(tags) if tags else '未检出日月牌'
        best_idx, best_score = None, -10**9
        body_start = 2 if ch['lines'] and ch['lines'][0].startswith('#') else 1
        for idx in range(body_start, len(ch['lines']) + 1):
            ln = ch['lines'][idx - 1]
            sc = _signal_score(ln, focus_set) + min(4, sum(1 for a in top_anchors[:25] if a in ln)) * 3
            if idx <= 4:
                sc += 2
            if sc > best_score:
                best_idx, best_score = idx, sc
        if best_idx is None:
            rows.append((n, 0, f'- 第{n}章《{ch["title"]}》｜{date_s}｜（本章正文段数极少）'))
            continue
        line = ch['lines'][best_idx - 1]
        focus = next((a for a in top_anchors[:40] if a in line), '')
        row = f'- 第{n}章《{ch["title"]}》｜{date_s}｜[段{best_idx}] {clip_quote(line, focus, 68)}'
        rows.append((n, best_score + int(n / max(1, earlier_nums[-1]) * 5), row))
    return rows
