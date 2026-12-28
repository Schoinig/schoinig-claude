import { expect, test } from 'claude-code/testing';

const HINT = {
    plugin: 'statusline',
    component: 'PromptHint',
    surface: 'terminal',
    props: { isDraft: false, isWorking: false, hint: 'auto mode on' },
    viewport: { columns: 150, rows: 40 },
} as const;

const USAGE = {
    startedAt: 0,
    context: { tokens: 46000, window: 200000, percent: 23 },
    rateLimits: [
        { kind: 'five_hour', percentUsed: 24, resetsAt: '2025-02-01T16:00:00.000Z' },
        { kind: 'seven_day', percentUsed: 41 },
    ],
    cost: { usd: 0.85 },
};

test('the script gets the figures and its line is drawn under the hint', async ($, on) => {
    let input: unknown;
    let columns: string | undefined;
    on('session.model', () => ({ value: 'claude-opus-5-6[1m]' }));
    on('session.cwd', () => ({ value: '/home/x/projects' }));
    on('session.usage', () => ({ value: USAGE }));
    on('process.run', (_, e) => {
        input = JSON.parse(e.init?.stdin ?? '');
        columns = e.init?.env?.COLUMNS;
        const stdout =
            '\x1b[1;34m◆ Opus\x1b[0m   \x1b[32m██░ 23%\x1b[0m\x1b[2m (46k/200k)\x1b[0m\nsecond row\n';

        return { value: { exitCode: 0, stdout, stderr: '' } };
    });
    on('ui.render', ($, e) => {
        const { Text } = $.ui.resolve(e);

        return <Text>engine hint</Text>;
    });

    const ui = await $.ui.mount(HINT);

    expect(input).toEqual({
        cwd: '/home/x/projects',
        model: { display_name: 'Opus 5.6' },
        cost: { total_cost_usd: 0.85 },
        context_window: {
            total_input_tokens: 46000,
            context_window_size: 200000,
            used_percentage: 23,
        },
        rate_limits: {
            five_hour: { used_percentage: 24, resets_at: 1738425600 },
            seven_day: { used_percentage: 41 },
        },
    });
    expect(columns).toBe('150');
    expect(await ui.find({ type: 'Text', text: /engine hint/ })).toBeDefined();
    const model = await ui.find({ type: 'Text', text: /^◆ Opus$/ });
    expect(model?.props.color).toBe('ide');
    expect(model?.props.bold).toBe(true);
    const bar = await ui.find({ type: 'Text', text: /^██░ 23%$/ });
    expect(bar?.props.color).toBe('success');
    const tokens = await ui.find({ type: 'Text', text: /^ \(46k\/200k\)$/ });
    expect(tokens?.props.dimColor).toBe(true);
    expect(await ui.find({ type: 'Text', text: /second row/ })).toBeDefined();
    expect(await ui.find({ type: 'Text', text: /\x1b/ })).toBeUndefined();
    await ui.unmount();
});

test('a failing script leaves the hint line alone', async ($, on) => {
    on('session.model', () => ({ value: 'claude-opus-5-6' }));
    on('session.cwd', () => ({ value: '/' }));
    on('session.usage', () => ({ value: USAGE }));
    on('process.run', () => ({ value: { exitCode: 127, stdout: '', stderr: 'jq: not found' } }));
    on('ui.render', ($, e) => {
        const { Text } = $.ui.resolve(e);

        return <Text>engine hint</Text>;
    });

    const ui = await $.ui.mount(HINT);

    expect((await ui.find({ type: 'Text' }))?.text).toBe('engine hint');
    await ui.unmount();
});
