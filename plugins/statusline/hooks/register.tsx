import type { Register, SessionUsage } from 'claude-code';

type Style = { bold?: true; dimColor?: true; color?: string };
type Span = Style & { text: string };

// Theme colors: stronger than the terminal's plain ones, and they follow the theme.
const COLORS: Record<string, string> = {
    31: 'error',
    32: 'success',
    33: 'warning',
    34: 'ide',
};

// Text draws no escape sequences, so turn the ones statusline.sh writes
// (reset, bold, dim, four colors) into props.
function spans(line: string): Span[] {
    const found: Span[] = [];
    let style: Style = {};

    // split with a capture group: text at even places, SGR codes at odd ones
    line.split(/\x1b\[([\d;]*)m/).forEach((part, i) => {
        if (i % 2 === 0) {
            if (part) found.push({ ...style, text: part });
            return;
        }
        for (const code of part.split(';')) {
            if (code === '' || code === '0') style = {};
            else if (code === '1') style = { ...style, bold: true };
            else if (code === '2') style = { ...style, dimColor: true };
            else if (COLORS[code]) style = { ...style, color: COLORS[code] };
        }
    });

    return found;
}

// "claude-opus-5-6[1m]" -> "Opus 5.6"; anything else is shown as it is
function modelName(id: string): string {
    const match = /^claude-([a-z]+)-(\d+)(?:-(\d{1,2}))?(?!\d)/.exec(id);
    if (!match) return id;
    const [, family = '', major, minor] = match;

    return `${family.charAt(0).toUpperCase()}${family.slice(1)} ${major}${minor ? `.${minor}` : ''}`;
}

// The JSON a statusLine command gets, as far as statusline.sh reads it.
function scriptInput(cwd: string, model: string, usage: SessionUsage): string {
    const limits = usage.rateLimits.map(({ kind, percentUsed, resetsAt }) => [
        kind,
        {
            used_percentage: percentUsed,
            resets_at: resetsAt === undefined ? undefined : Date.parse(resetsAt) / 1000,
        },
    ]);

    return JSON.stringify({
        cwd,
        model: { display_name: modelName(model) },
        cost: { total_cost_usd: usage.cost?.usd },
        context_window: {
            total_input_tokens: usage.context.tokens,
            context_window_size: usage.context.window,
            used_percentage: usage.context.percent,
        },
        rate_limits: Object.fromEntries(limits),
    });
}

export const register: Register = (on) => {
    // New figures: draw again, which runs the script again.
    on('session.measure', ($, e, next) => {
        $.ui.invalidate('ui.render');

        return next(e);
    });

    on('ui.render', { component: 'PromptHint', surface: 'terminal' }, async ($, e, next) => {
        const [hint, cwd, model, usage] = await Promise.all([
            next(e),
            $.session.cwd(),
            $.session.model(),
            $.session.usage(),
        ]);
        const columns = e.viewport?.columns;
        const { exitCode, stdout } = await $.process.run([`${$.plugin.root}/statusline.sh`], {
            cwd,
            env: columns === undefined ? {} : { COLUMNS: String(columns) },
            stdin: scriptInput(cwd, model, usage),
            timeoutMs: 5000,
        });
        const text = stdout.trimEnd();
        if (exitCode !== 0 || !text) return hint;

        const { Box, Text } = $.ui.resolve(e);

        return (
            <Box flexDirection="column">
                {hint}
                {text.split('\n').map((line) => (
                    <Text wrap="truncate-end">
                        {spans(line).map(({ text, ...style }) => (
                            <Text {...style}>{text}</Text>
                        ))}
                    </Text>
                ))}
            </Box>
        );
    });
};
