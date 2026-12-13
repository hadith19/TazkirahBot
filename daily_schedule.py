"""Per-server daily scheduling helpers. All scheduled times are UTC."""
import re

def parse_time(value):
    match = re.fullmatch(r'(\d{1,2}):(\d{2})', value.strip())
    if not match:
        raise ValueError('Use 24-hour UTC time like 13:30.')
    hour, minute = map(int, match.groups())
    if hour > 23 or minute > 59:
        raise ValueError('Time must be between 00:00 and 23:59 UTC.')
    return f'{hour:02d}:{minute:02d}'

def parse_input(text):
    """Parse channel mention / optional time; None means leave setting unchanged."""
    words = text.strip().split()
    if not words:
        return None, None, False
    if len(words) == 1 and words[0].lower() in ('off', 'none', 'disable', 'stop'):
        return None, None, True
    channel, time = None, None
    for word in words:
        if word.lower() in ('time', 'utc'):
            continue
        match = re.fullmatch(r'<#(\d+)>', word)
        if match:
            if channel is not None: raise ValueError('Specify only one channel.')
            channel = int(match.group(1))
        elif ':' in word:
            if time is not None: raise ValueError('Specify only one time.')
            time = parse_time(word)
        else:
            raise ValueError('Use #channel and/or HH:MM, or off.')
    if channel is None and time is None:
        raise ValueError('Use #channel and/or HH:MM, or off.')
    return channel, time, False

def due(now, time_str, last_date):
    """Send once per UTC day at or after scheduled time, including after restart."""
    scheduled = parse_time(time_str)
    return (now.strftime('%Y-%m-%d') != last_date and
            now.strftime('%H:%M') >= scheduled)

def default_time(hour):
    return f'{int(hour):02d}:00'
