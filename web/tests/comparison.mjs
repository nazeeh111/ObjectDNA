import {chromium,expect} from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import fs from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const base=process.env.OBJECTDNA_URL||'http://127.0.0.1:8768';
const output=path.resolve(process.env.OBJECTDNA_CAPTURE_DIR||path.join(root,'web/.cache/comparison'));
const browser=await chromium.launch();
try{
  await fs.mkdir(output,{recursive:true});
  const context=await browser.newContext({reducedMotion:'reduce'});
  const page=await context.newPage();
  const errors=[];
  page.on('pageerror',error=>errors.push(error.message));
  const buffer=await fs.readFile(path.join(root,'docs/presentation/edited-project.json'));
  const opened=await context.request.post(base+'/api/project/open',{
    multipart:{file:{name:'project.json',mimeType:'application/json',buffer}},
  });
  expect(opened.ok()).toBe(true);
  const result=await opened.json();
  const url=base+'/api/project/'+result.id+'/compare';
  const report=await (await context.request.get(url)).json();
  expect(report.lost).toBe(31);
  expect(report.point_count).toBe(2392);
  for(const width of [320,390,768,1440]){
    await page.setViewportSize({width,height:880});
    const first=await page.goto(url+'?format=html');
    expect(first.ok()).toBe(true);
    expect(await first.text()).not.toContain(report.normalized_points_sha256);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBe(width);
    const slider=page.getByRole('slider');
    await slider.press('Home');
    await expect(slider).toBeFocused();
    await expect(page.locator('#movement')).toContainText(report.support_sweep[0][3]+' left');
    await page.getByRole('button',{name:'Reset to 1.2%'}).press('Enter');
    await expect(slider).toHaveValue('12');
    await expect(page.locator('#movement')).toContainText('31 left');
    await expect(page.locator('tr.changed')).toHaveCount(1);
    await page.screenshot({path:path.join(output,'comparison-'+width+'.png'),fullPage:true});
    const audit=await new AxeBuilder({page}).withTags(['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22aa']).analyze();
    expect(audit.violations.map(v=>[v.id,v.nodes.map(n=>[n.target,n.failureSummary])])).toEqual([]);
  }
  const holes=[{x:20,y:15,radius:5},{x:45,y:17,radius:7}];
  let id=result.id;
  for (const layout of [holes,[...holes].reverse(),[holes[1]]]) {
    const spec={family:'block',parameters:{width:60,depth:40,height:30,thickness:4},holes:layout};
    const response=await context.request.post(base+'/api/edit',{data:{id,spec}});
    expect(response.ok()).toBe(true);
    id=(await response.json()).id;
  }
  await page.setViewportSize({width:320,height:780});
  const comparisons=base+'/api/project/'+id+'/compare?format=html&before=3&after=';
  await page.goto(comparisons+'4');
  await expect(page.locator('tr.changed')).toHaveCount(0);
  await page.goto(comparisons+'5');
  await expect(page.locator('tr.changed')).toHaveCount(1);
  await expect(page.locator('tr.changed')).toContainText('Bore (20, 15)');
  await expect(page.locator('tr.changed td').last()).toHaveText('—');
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBe(320);
  await page.screenshot({path:path.join(output,'comparison-bores-320.png'),fullPage:true});
  expect(errors).toEqual([]);
}finally{await browser.close();}
