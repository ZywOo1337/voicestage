"""从本次指令的设备回执生成口播。旧终端缺少细节时沿用简短回执。"""
import re

TITLES = ('声音的旅程', '时域波形', '频谱分析', '语音识别', '语音合成', '课堂小结')
NUM = '零一二三四五六七八九'


def number(n):
    if n < 10:
        return NUM[n]
    a, b = divmod(n, 10)
    return (NUM[a] if a > 1 else '') + '十' + (NUM[b] if b else '')


def duration(seconds):
    m, s = divmod(seconds, 60)
    minute = '两' if m == 2 else number(m)
    if not s and m:
        return minute + '分钟'
    prefix = minute + '分' + ('零' if s < 10 else '') if m else ''
    return prefix + ('两' if s == 2 and not m else number(s)) + '秒'


def explain_page(page, freq, option):
    if page == 1:
        return '先听一个声音，再看看它的波形。', '轻快'
    if page == 2 and freq:
        cycles = '两' if freq == 2 else NUM[freq]
        return f'{NUM[freq]}百赫兹，十毫秒里有{cycles}个周期。', '自然'
    if page == 3 and freq:
        return f'看最高的谱线，它在{NUM[freq]}百赫兹。', '自然'
    if page == 4:
        if option is None:
            return '试试把翻页的页，换成夜晚的夜。', '自然'
        return [('这条指令会让平板翻页。', '自然'),
                ('读音相同，单看文字就会漏掉。', '提醒'),
                ('手机只报剩余时间，计时不会停。', '自然')][option]
    if page == 5:
        if option is None:
            return '选一种语气，听我说同一句话。', '轻快'
        return '还剩一分钟。', ('自然', '轻快', '提醒')[option]
    if page == 6:
        if option is None:
            return '四百赫兹，十毫秒里有几个周期？', '自然'
        return [('再算一下，十毫秒是百分之一秒。', '提醒'),
                ('答对了，正好是四个周期！', '轻快'),
                ('四十个周期，需要一百毫秒。', '提醒')][option]
    return TITLES[page-1] + '。', '自然'


def narrate(cmd, replies, fallback, style, explain=False):
    states = {r['device']: r.get('state') or '' for r in replies}
    action, target = cmd['action'], cmd['target']
    pad, phone = states.get('pad', ''), states.get('phone', '')
    match = re.search(r'第([1-6])页', pad)
    page = int(match[1]) if match else None
    pos = '第' + NUM[page] + '页' if page else ''
    if target == 'pad':
        if action == 'close':
            return '课件已经关了。', '自然'
        if not page:
            return ('先打开课件吧。', '提醒') if pad == '课件未打开' else (fallback, style)
        if '休息中' in pad:
            return f'正在休息，停在{pos}。', '自然'
        hz = re.search(r' · ([2-8])00 Hz$', pad)
        freq = int(hz[1]) if hz and page in (2, 3) else None
        answer = re.search(r' · 选项([1-3])$', pad)
        if explain or (action in ('wave', 'spectrum') and freq):
            return explain_page(page, freq, int(answer[1])-1 if answer else None)
        if action == 'query':
            detail = f'，{NUM[freq]}百赫兹' if freq else ''
            return f'{pos}，{TITLES[page-1]}{detail}。', '自然'
        if page == 1 and action != 'open':
            return '回到第一页，声音的旅程。', style
        return ('课件打开了，从声音的旅程开始。', '第二页，先看时域波形。',
                '第三页，换个角度看频谱。', '第四页，来试试语音识别。',
                '第五页，听听语音合成的效果。', '到最后一页了，一起做道题吧。')[page-1], style
    stamp = re.fullmatch(r'(计时中|已暂停|准备计时|时间到) · ([0-5]\d):([0-5]\d)', phone)
    if not stamp:
        return fallback, style
    sec = int(stamp[2])*60 + int(stamp[3])
    left = duration(sec)
    if target == 'both':
        if action == 'finish':
            return '展示结束，课件已关，计时已重置。', '轻快'
        if not page:
            return fallback, style
        if action == 'begin':
            return f'课件打开了，{left}倒计时开始！', '轻快'
        if action == 'break':
            return f'先休息一下，还剩{left}。', '自然'
        return f'回到{pos}，还剩{left}。', '轻快'
    if not sec:
        return '时间到了。', '提醒'
    if action == 'query':
        if stamp[1] == '已暂停':
            return f'计时暂停了，还剩{left}。', '自然'
        if stamp[1] == '准备计时':
            return f'定了{left}，还没开始。', '自然'
        if sec <= 30:
            return f'还剩{left}，准备收尾。', '提醒'
        return f'还有{left}。', '自然'
    if action in ('one', 'three', 'five'):
        return f'设好了，{left}，等你说开始。', '自然'
    if action == 'start':
        return f'{left}倒计时，现在开始！', '轻快'
    if action == 'reset':
        return f'计时器已重置为{left}。', '自然'
    if action in ('add', 'sub') and stamp[1] == '准备计时':
        return f'倒计时改成了{left}。', '自然'
    prefix = {'add':'时间延长了', 'sub':'时间调短了', 'pause':'暂停了', 'resume':'继续计时'}[action]
    return f'{prefix}，还剩{left}。', '提醒' if sec <= 30 else '自然'
