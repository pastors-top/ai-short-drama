// Requires globalThis.mainlinePreviewFixture = {finishedProjectId, reviewProjectId}.
// Uses existing completed/review fixtures; never starts generation or changes a plan.
const fixture=globalThis.mainlinePreviewFixture;
if(!fixture)throw new Error('Set mainlinePreviewFixture before running this test');
const studio=id=>'#/studio?projectId='+id;
await page.evaluate(hash=>{location.hash=hash},studio(fixture.finishedProjectId));
const play=page.getByRole('button',{name:'播放成片',exact:true});
await expect(play).toBeEnabled();
let started,release,settled;
const began=new Promise(resolve=>{started=resolve});
const held=new Promise(resolve=>{release=resolve});
const done=new Promise(resolve=>{settled=resolve});
await page.route('**/render-assets/*/access',async route=>{
  started();await held;
  try { await route.continue(); } catch { /* The project change aborts this request. */ }
  finally {settled()}
});
try {
  await play.click();
  await began;
  await expect(page.getByRole('button',{name:'正在读取成片…',exact:true})).toBeDisabled();
  // Same Vue view, different project: intentionally exercise query-only routing.
  await page.evaluate(hash=>{location.hash=hash},studio(fixture.reviewProjectId));
  await expect(page.getByRole('button',{name:'保存剧本修改',exact:true})).toBeVisible();
  await page.evaluate(hash=>{location.hash=hash},studio(fixture.finishedProjectId));
  await expect(play).toBeEnabled();
} finally {
  release();await done;await page.unroute('**/render-assets/*/access');
}
await play.click();
await page.waitForFunction(()=>{
  const video=document.querySelector('.final-output video');
  return video && video.readyState>=1 && !video.error;
},{timeout:15000});
const metadata=await page.locator('.final-output video').evaluate(video=>({duration:video.duration,width:video.videoWidth,height:video.videoHeight,readyState:video.readyState}));
await expect(page.getByRole('button',{name:'下载成片',exact:true})).toBeEnabled();
return {abortedPreviewDidNotLockNewProject:true,realPreviewLoaded:metadata};
