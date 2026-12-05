// Run with tabbit-cli nodejs on a logged-in SCRIPT/REVIEW test project.
// This edits the active test draft; it does not approve or generate video.
const title=page.getByRole('textbox',{name:'片名',exact:true});
await title.fill('归途 · 保存与刷新验证');
await page.getByRole('button',{name:'保存剧本修改',exact:true}).click();
await expect(page.getByText('剧本修改已保存，可以稍后回来继续确认。',{exact:true})).toBeVisible();
await expect(page.getByRole('button',{name:'保存剧本修改',exact:true})).toBeDisabled();
await page.reload({waitUntil:'domcontentloaded'});
await expect(title).toHaveValue('归途 · 保存与刷新验证');

let conflictTriggered=false;
await page.route('**/productions/*/actions',async route=>{
  const request=route.request();
  const body=request.postDataJSON();
  if(body.action==='save' && !conflictTriggered) {
    conflictTriggered=true;
    // A real concurrent save reaches the API before the user's stale revision.
    const response=await page.request.post(request.url(),{
      headers:await request.allHeaders(),
      data:{action:'save',revision:body.revision,plan:{...body.plan,title:'另一会话的保存'}}
    });
    expect(response.status()).toBe(200);
  }
  await route.continue();
});
await title.fill('归途 · 冲突后保留我的编辑');
await page.getByRole('button',{name:'保存剧本修改',exact:true}).click();
await expect(page.getByRole('alert')).toContainText('制作状态已更新');
await expect(title).toHaveValue('归途 · 冲突后保留我的编辑');
await expect(title).toBeEnabled();
await page.unroute('**/productions/*/actions');
await page.getByRole('button',{name:'保存剧本修改',exact:true}).click();
await expect(page.getByText('剧本修改已保存，可以稍后回来继续确认。',{exact:true})).toBeVisible();
await page.reload({waitUntil:'domcontentloaded'});
await expect(title).toHaveValue('归途 · 冲突后保留我的编辑');
return {savedAfterReload:true,conflictTriggered,localEditsPreserved:true,conflictRecovered:true,url:page.url()};
