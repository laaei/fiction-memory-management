from __future__ import annotations
from pathlib import Path
import re
DEFAULT_CONFIG = {'schema_version': 1, 'chapter_digits': 6, 'summary_chunk_size': 10, 'recent_raw_chapters': 2, 'max_context_events': 50, 'max_open_loops': 20, 'max_source_excerpts': 20, 'outline_lookahead': 5, 'max_world_chars_per_file': 15000, 'recent_card_summaries': 3, 'term_explanation_max_lag_paragraphs': 10, 'max_term_candidate_warnings': 20, 'term_candidates_as_errors': False, 'term_candidate_stopwords': [], 'max_context_chars': 25000, 'recent_tail_chars': 1800, 'writer_recent_full': 2, 'pinned_world_sections': [], 'style_ref_chapters': 5, 'style_strict': False, 'max_context_characters': 6, 'summary_max_chars': 2000, 'world_section_budget_chars': 1800, 'coined_term_gate': 'error', 'coined_term_extra_suffixes': [], 'term_discovery_extra_cut_chars': [], 'term_discovery_ignore': [], 'term_discovery_extra_generic_stop': [], 'character_history_keep': 20, 'character_source_refs_keep': 30, 'max_character_ties_warn': 8, 'max_loop_notes_chars_warn': 300, 'deslop_review_strict': True, 'deslop_dash_min_count': 8, 'deslop_dash_min_per_k': 3.0, 'deslop_whitelist_file': '.deslop-whitelist', 'deslop_outline_copy_min_chars': 16, 'deslop_soft_cap_per_chapter': 14, 'min_hook_score': 0.0, 'deslop_narr_exclaim_min_count': 8, 'deslop_narr_exclaim_per_k': 2.5, 'deslop_dry_narration_enabled': True, 'deslop_dry_conn_per_k': 7.5, 'deslop_dry_de_per_k': 25.0, 'deslop_not_is_review_min': 3, 'deslop_review_flavor_penalty': 7, 'deslop_soft_flavor_cap': 8, 'style_anchor_chapters': [], 'max_dialogue_sentence_chars': 56, 'deslop_dialogue_tag_min_paras': 20, 'deslop_dialogue_tag_min_ratio': 0.88, 'deslop_dialogue_sandwich_min_ratio': 0.25, 'deslop_dialogue_filler_min': 3}
EVENT_DURABILITY_VALUES = {'persistent', 'episodic'}
EVENT_CURRENCY_VALUES = {'current', 'superseded', 'closed'}
TERM_MODES = {'inline', 'same_scene', 'contextual', 'previously_explained', 'deferred', 'delayed_payoff'}
TERM_STATUS_VALUES = {'active', 'archived'}
TERM_CANDIDATE_STOPWORDS = {'正史', '草稿', '作者', '读者', '主角', '本章', '正文', '设定', '章节', '事件', '伏笔', '人物', '世界观', '状态', '引文', '账本', '模板', '摘要', '大纲', '细纲', '修订', '版本', '回填', '上下文', '校验', '规则补丁', '故事', '剧情', '章节卡', '不会', '不能', '不要', '必须', '可以', '只有', '没有', '不是', '就是', '禁止', '注意', '核心', '关键', '原则', '例外', '唯一', '前提', '限制', '规则'}
TERM_EXPLAIN_CUE_RE = re.compile('(是[一那这]?[种个位只头座本幅块把项门]?|就是|指的?是?|叫[做称]?|所谓|也就是|简单说|说白了|相当于|属于|代价|用来|专门用来|作用是|消耗|能量)')
DIRECTORIES = ['manuscript/chapters', 'drafts', 'context', 'memory/chapter_cards', 'memory/summaries', 'memory/characters', 'memory/world', 'memory/state', 'memory/templates', 'memory/character_history']
CANON_STATUSES = {'canon_text', 'author_setting', 'planned', 'inferred', 'retconned'}
OUTLINE_STATUSES = {'canon_text', 'draft', 'planned'}
TRUTH_STATUSES = {'canon_text', 'author_setting', 'planned'}
DEFAULT_COINED_SUFFIXES = ('液', '剂', '丹', '膏', '丸', '粉', '浆', '髓', '晶', '胶', '符', '诀', '甲', '铠')
_COINED_BOUNDARY_CHARS = set('的了着过你我他她它们这那哪一些几每各半全也都又再还很更不没无未曾已将要能会要去来在是有和跟同与或把被让叫从向往到给对按依靠凭用拿抓握攥喝吞服吃灌递塞掏摸取买卖换借还分倒装盛推拉拽抬扛背抱踢打砸撞劈砍刺射扔抛甩飞冲跑跳走奔站坐躺趴蹲跪低仰转回偏侧斜正竖瓶支管盒包袋箱块枚颗粒滴杯壶桶罐条根张片件套餐双副只头匹尾群批堆叠上下里外中前后旁边内间处边点一二三四五六七八九十百千万第号炉锅碗瓢盆勺扎捆摞针就出租掷种')
_COINED_STRIP_LEFT_CHARS = set('涂蘸抹擦敷')
_COINED_BAD_FIRST_CHARS = set('级性质类型量率度感值态')
_COINED_RIGHT_VERB_CHARS = set('住下起来开入化散完尽掉成了着过中里时后前把被给向到和与或同稳运转发挥爆冲轰击伤杀死灭护防守攻防')
_COINED_GENERIC_STOP = {'液体', '血液', '汗液', '眼泪', '药水', '溶液', '药剂', '丹药', '弹药', '干粉', '晶石', '晶体', '水晶', '味精', '花粉', '面粉', '粉末', '脂粉', '米粉', '奶粉', '糖浆', '血浆', '脑浆', '岩髓', '精髓', '骨髓', '符纸', '音符', '口诀', '秘诀', '膏药', '药膏', '药丸', '泥丸', '丹田', '膏肓', '脂膏', '民脂', '胶着', '胶泥', '胶布', '胶囊'}
_COINED_NAME_RES = (re.compile('(?:名叫|叫做|称作|称为|称之为|谓之|俗称|代号是|代号叫|命名为)[“「]?([\\u4e00-\\u9fff]{2,8})'),)
_CN_DIGITS = {'零': 0, '〇': 0, '一': 1, '二': 2, '两': 2, '三': 3, '四': 4, '五': 5, '六': 6, '七': 7, '八': 8, '九': 9}
_CN_UNITS = {'十': 10, '百': 100, '千': 1000}
_DRAFT_HEADING_RE = re.compile('^#{1,3}\\s*第\\s*([0-9一二三四五六七八九十百千零两]+)\\s*章[^\\n]*$')
_QC_AI_PATTERNS = [('三段式排比', '不是[^。]{2,20}[，、][^。]{2,20}[，、]?(而是|更是)[^。]{2,20}'), ('强行升华', '(这一刻|此刻|终于明白|终于懂得|恍然大悟)[^。]{0,30}(意义|道理|真相|真谛)'), ('抽象形容词堆砌', '(深邃|莫测|莫名|某种|仿佛|似乎|宛如)(的)?[^。]{0,10}(气息|眼神|力量|感觉|氛围)'), ('无信息过渡', '(与此同时|另一方面|综上所述|总的来说|不仅仅是)[，、]'), ('章末总结', '(这就是|这便是|由此可见|不得不说)[^。]{0,20}。\\s*$'), ('万能比喻', '(如潮水般|如猛兽般|像一头蛰伏|如梦魇般|铺天盖地般)'), ('情绪贴标签', '(愤怒|恐惧|悲伤|激动|震惊|紧张)(地|得)(说|喊|叫|问|颤抖)'), ('论文式长句', '[^。！？；]{60,}[，、][^。！？；]{40,}。')]
_QC_HOOK_SIGNALS = [('[？?]\\s*$', '疑问句收尾'), ('[…\\.]{3,}\\s*$', '省略号留白'), ('(突然|忽然|猛地|就在这时|下一秒|紧接着)[^。]{0,25}。\\s*$', '突发事件'), ('(没想到|然而|但是|却)[^。]{0,25}。\\s*$', '转折收尾')]
_QC_PAYOFF_WORDS = ['反', '却', '没想', '忽然', '突然', '竟然', '居然', '原来', '露出', '冷笑', '震惊', '愣', '傻', '脸色', '破防', '打脸', '反转']
_FLAVOR_RULES = [('他的眼神中透露出一种?[^。]{0,12}(深邃|复杂|难以言喻)[^。]{0,8}', '抽象情绪填充', 3), ('(这一刻|那一刻|此时此刻)[，,][^。]{0,20}(忽然|突然|仿佛|似乎)(明白|懂得|意识到|领悟)[^。]{0,20}', '空洞感悟', 3), ('与此同时[，,][^。]{0,30}(另一场|在[^。]{0,10}(深处|远方|角落))[^。]{0,20}(正在|正)', '万能转场', 3), ('(仿佛|似乎|好像)隐藏着?[^。]{0,15}(无尽的?|无数的?|难以言喻的?)', '空洞修辞', 2), ('这?就是?[^。]{0,8}命运(的安排|的捉弄)', '总结式旁白', 2), ('(不是|并非)[^。]{2,20}[，,]\\s*而是[^。]{2,20}', '机械对仗', 2), ('有的人[^。！？\\n]{0,25}有的人[^。！？\\n]{0,25}有的人', '重复排比', 2), ('[^。]{0,10}(深深地?|深深地)(看了?|吸了?|呼吸)[^。]{0,10}', '机械动作', 1), ('整个(场面|空间|房间|大厅)[^。]{0,10}(陷入|归于)[^。]{0,6}(死寂|寂静|沉默)', '套话场景', 2), ('(嘴角|唇角)(勾起|扬起|泛起)[^。]{0,10}(一丝|一抹)[^。]{0,8}(笑|弧度|冷笑|嘲讽)', '套话表情', 2), ('心中(五味杂陈|百感交集|翻江倒海|掀起惊涛骇浪)', '成语情绪', 2), ('([^。]{0,15})(不由得|忍不住|不禁)(心头|心中|心里)?[^。]{0,15}', '弱动词填充', 1), ('如(同|若)[^。]{0,12}(一般|一样|般)[^。]{0,10}', '机械明喻', 1), ('([。！？\\n])([^\\n。！？]{200,}[。！？])', '超长段落', 1), ('^\\s*[-—]{3,}\\s*$', '分隔符异常', 1)]
_FLAVOR_DLG_RULES = ['^\\s*[「\\"\'](请允许我|恕我直言|我得承认)[^」\\"\']*[」\\"\']?\\s*$']
_HD_HOOK_TYPES = [('★★★★★', ['死了', '喘不上气', '倒计时', '最后一秒', '来不及']), ('★★★★★', ['其实我是', '真名', '马甲', '身份', '原来他', '并不是']), ('★★★★', ['然而', '没想到', '却', '反而', '结果', '真相是']), ('★★★★', ['脚步声', '越来越近', '正在靠近', '门外', '背后', '回头']), ('★★★★', ['目标是', '只剩', '唯一的机会', '来不及']), ('★★★', ['？', '为什么', '是谁', '怎么', '难道']), ('★★★', ['沉默', '愣住', '脸色', '手指', '发抖', '冷汗']), ('★★', ['即将', '接下来', '马上', '就要'])]
_HD_PAYOFF_KEYWORDS = ['打脸', '跪', '震惊', '全场', '目瞪口呆', '不敢置信', '傻眼', '真香', '逆袭', '翻身', '无敌', '碾压', '吊打', '反杀', '翻盘', '原来', '马甲', '真实身份', '隐藏', '大佬', '突破', '进阶', '晋升', '觉醒', '顿悟', '变强', '守护', '救下', '护住', '挡在', '掌声', '欢呼', '崇拜', '羡慕', '追捧', '冷笑', '淡淡道', '轻描淡写', '随手']
_HD_AI_PATTERNS = ['然而[，,]', '不禁', '眼中闪过一丝', '嘴角勾起', '空气仿佛凝固', '心中五味杂陈', '深深地看', '深吸一口气', '瞳孔骤缩', '如同|宛如|仿佛']
_META_DISCOURSE_RE = re.compile('第[一二三四五六七八九十0-9]+章|本章|前文|上文|读者|作者|剧情|细纲')
DEFAULT_DRAFT_BANNED_PHRASES = ['然而，', '然而,', '不禁', '忍不住', '仿佛', '宛如', '如同', '深吸一口气', '瞳孔骤缩', '嘴角勾起', '与此同时', '另一方面', '眼中闪过一丝']
_REN_AI_RE = re.compile('(?:也|还|都)?没认(?=[！!。，”\\"\\s]|$)|我认了|认栽')
_STRONG_EXPLAIN_CUE_RE = re.compile('(就是|指的是|指什么|叫做|称为|所谓|也就是|简单说|说白了|相当于|属于|专门用来|用来|作用是)')
SKILL_ROOT = Path(__file__).resolve().parents[2]
TEMPLATES_DIR = SKILL_ROOT / 'assets' / 'templates'
APP_DESCRIPTION = 'Initialize, inspect, validate, promote, audit, and build context for long-form novel memory.'
