param([Parameter(Mandatory=$true)][string]$BaseUrl, [Parameter(Mandatory=$true)][string]$ProjectId, [Parameter(Mandatory=$true)][string]$NovelId, [Parameter(Mandatory=$true)][string]$CharacterId)
$ErrorActionPreference = 'Stop'
$base = "$($BaseUrl.TrimEnd('/'))/api/v1/projects/$ProjectId/script-authoring"
function send($method,$path,$data) { Invoke-RestMethod -Method $method -Uri "$base$path" -ContentType 'application/json' -Body ($data | ConvertTo-Json -Depth 10) }
function expect-status($status,$method,$path,$data) {
    try { $null=send $method $path $data; throw "Expected HTTP $status, request succeeded" }
    catch { if ($_.Exception.Response.StatusCode.value__ -ne $status) { throw } }
}
$null = send Put "/novels/$NovelId/association" @{}
$s = send Post '/scripts' @{novel_id=$NovelId;title='M3 verification'}
$e = send Post "/episodes/by-parent/$($s.id)" @{episode_number=1;title='Episode'}
$c = send Post "/scenes/by-parent/$($e.id)" @{scene_number=1;title='Scene';content='Action'}
$d = send Post "/dialogues/by-parent/$($c.id)" @{character_id=$CharacterId;line='Hello';order_index=0}
$h = send Post "/shots/by-parent/$($c.id)" @{shot_number=1;shot_type='medium';camera='fixed';action='enters';duration_ms=3000}
$b1 = send Post "/storyboards/by-parent/$($h.id)" @{prompt='first'}
$b2 = send Post "/storyboards/by-parent/$($h.id)" @{prompt='second'}
if ($b1.version -ne 1 -or $b2.version -ne 2 -or $b1.id -eq $b2.id) { throw 'Storyboard version failure' }
$updated = send Put "/scenes/$($c.id)" @{scene_number=1;title='Updated';content='Action';revision=$c.version}
if ($updated.id -ne $c.id -or $updated.version -ne 2) { throw 'Stable ID or revision failure' }
expect-status 409 Put "/scenes/$($c.id)" @{scene_number=1;title='Stale';content='Action';revision=$c.version}
expect-status 409 Post "/shots/by-parent/$($c.id)" @{shot_number=1;shot_type='medium';camera='fixed';action='duplicate';duration_ms=1}
expect-status 400 Post "/shots/by-parent/$($c.id)" @{shot_number=2;shot_type='medium';camera='fixed';action='bad';duration_ms=0}
$list = @(Invoke-RestMethod -Uri "$base/storyboards/by-parent/$($h.id)")
if ($list.Count -ne 2) { throw 'Storyboard list failure' }
Write-Host "M3 verification passed; created script $($s.id) in the supplied test project."
