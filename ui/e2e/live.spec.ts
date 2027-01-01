import { readFile, writeFile } from 'node:fs/promises';
import { expect, test } from '@playwright/test';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { once } from 'node:events';
const root = fileURLToPath(new URL('../../', import.meta.url));
const dsn = process.env.RAIL_LENS_TEST_DATABASE_URL;
test('live acquisition, freeze, resume cursor, controls and replay', async ({ page }) => {
  test.skip(!dsn, 'Needs isolated PostgreSQL');
  const child = spawn(root + '.venv/bin/python', ['-m', 'scripts.live-browser-server'], {
    cwd: root,
    env: { ...process.env, RAIL_LENS_DATABASE_URL: dsn },
  });
  let logs = '';
  child.stderr.on('data', (d) => (logs += d));
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  try {
    await expect.poll(() => logs, { timeout: 15000 }).toMatch(/http:\/\/127.0.0.1:\d+/);
    const url = logs.match(/http:\/\/127.0.0.1:\d+/)![0];
    await page.setViewportSize({ width: 1440, height: 1024 });
    await page.goto(url + '/workbench/#live');
    const click = (name: string) =>
      page.getByRole('button', { name, exact: true }).click({ timeout: 9000 });
    await click('Load live demo');
    await click('Start');
    await expect(page.locator('.live canvas')).toBeVisible();
    await expect(page.locator('.live section')).toContainText('valid');
    await click('Freeze view');
    await expect(page.locator('.live section')).toContainText('Jump to latest');
    await click('Jump to latest');
    await page.reload();
    await expect(page.locator('.live section')).toContainText('valid');
    await click('Pause acquisition');
    await click('Resume');
    await click('Trigger droop');
    await expect(page.locator('.live .finding')).toContainText('deterministic evidence summary');
    await expect(page.locator('.network')).toContainText('V+ #2');
    await click('U9');
    await expect(page.locator('.network')).toContainText('FAIL');
    if (process.env.RAIL_LIVE_SHOTS) {
      await page.waitForTimeout(1700);
      await page.screenshot({ path: root + 'docs/screens/live.png', fullPage: true });
    }
    await page.getByRole('button', { name: /^Inspect #/ }).click();
    await expect(page.getByRole('button', { name: 'All', exact: true })).toHaveAttribute(
      'aria-pressed',
      'true',
    );
    await click('Jump to latest');
    await expect(page.getByRole('button', { name: '10s', exact: true })).toHaveAttribute(
      'aria-pressed',
      'true',
    );
    await click('Evidence · p.1');
    await expect(page.getByLabel('Evidence region')).toBeVisible();
    await click('Live Testing');
    await click('Acknowledge');
    await expect(page.locator('.live aside').last()).toContainText('ACKNOWLEDGED');
    await page.getByText(/^Engineer notes/).click();
    await page.getByLabel('Engineer note', { exact: true }).fill('Load step to 200 mA');
    await click('Add note');
    await expect(page.getByText('Engineer notes · 1')).toBeVisible();
    await page.getByLabel('Live question').fill('Did temperature rise before the drop?');
    await click('Ask');
    await expect(page.locator('.finding')).toContainText('compare_windows');
    await expect(page.locator('.finding')).toContainText('not measured · Load step to 200 mA');
    await click('Withdraw note Load step to 200 mA');
    await expect(page.getByText('Engineer notes · 0')).toBeVisible();
    await expect(page.locator('.finding')).toContainText('Load step to 200 mA');
    await click('Pause auto AI');
    await click('Recover');
    await click('Resolve');
    await click('Resume auto AI');
    await click('Stop');
    for (const format of ['JSON', 'HTML']) {
      const event = page.waitForEvent('download');
      await page.getByRole('link', { name: 'Export ' + format }).click();
      const file = await readFile(await (await event).path(), 'utf8');
      if (format === 'JSON') expect(JSON.parse(file).session.state.totals.FAIL).toBeGreaterThan(0);
      else expect(file).toContain('RESOLVED');
    }
    await click('Replay incident');
    await expect(page.locator('.live footer')).toContainText('Replay');
    await click('Exit replay');
    await click('Replay');
    await expect(page.locator('.live footer')).toContainText('Replay');
    await click('Exit replay');
    await expect(page.locator('.live section')).toContainText('valid');
    await page.setViewportSize({ width: 390, height: 840 });
    if (process.env.RAIL_LIVE_SHOTS)
      await page.screenshot({ path: test.info().outputPath('mobile.png'), fullPage: true });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
    await page.setViewportSize({ width: 1440, height: 1024 });
    await page.getByLabel('Processing mode').selectOption('ollama');
    await click('Load live demo');
    await click('Start');
    await page.getByLabel('Scenario').selectOption('drop');
    await expect(page.getByRole('button', { name: 'Cancel AI' })).toBeVisible();
    await page.getByLabel('Live question').fill('Which components could be affected?');
    await click('Redirect');
    await expect(page.locator('.finding')).toContainText('v2');
    await click('Cancel AI');
    await expect(page.locator('.finding')).toContainText('cancelled');
    const sample = () => page.locator('.live canvas').getAttribute('data-drawn');
    const stamp = await sample();
    await expect.poll(sample).not.toEqual(stamp);
    await click('Stop');
    if (process.env.RAIL_LIVE_LATENCY) {
      await page.getByLabel('Processing mode').selectOption('offline');
      await page.locator('.live aside summary').first().click();
      await page.getByLabel('Frames / s').fill('1000');
      await click('Load live demo');
      await click('Start');
      const timings = await page.evaluate(async () => {
        const canvas = document.querySelector<HTMLCanvasElement>('.live canvas')!;
        const ages: number[] = [];
        let previous = '';
        const observer = new MutationObserver(() => {
          const time = canvas.dataset.drawn;
          if (time && time !== previous) {
            ages.push(Date.now() - Date.parse(time));
            previous = time;
          }
        });
        observer.observe(canvas, { attributes: true, attributeFilter: ['data-drawn'] });
        await new Promise((resolve) => setTimeout(resolve, 12000));
        observer.disconnect();
        return ages;
      });
      await click('Stop');
      expect(timings.length).toBeGreaterThan(25);
      const sorted = [...timings].sort((a, b) => a - b);
      await writeFile(
        process.env.RAIL_LIVE_LATENCY,
        JSON.stringify(
          {
            browser: page.context().browser()?.version(),
            rate: 1000,
            renderLimit: 15,
            seconds: 12,
            latestSampleAgeMs: timings,
            p95: sorted[Math.ceil(sorted.length * 0.95) - 1],
          },
          null,
          2,
        ) + '\n',
      );
    }
    expect(errors).toEqual([]);
  } catch (e) {
    console.error(logs.slice(-1400));
    throw e;
  } finally {
    if (child.exitCode === null) {
      const end = once(child, 'exit');
      child.kill('SIGTERM');
      await end;
    }
  }
});
