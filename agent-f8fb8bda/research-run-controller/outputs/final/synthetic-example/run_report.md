# Research run report

- case_id: `synthetic-rrc-001`
- status: **success**
- generated_at: 2026-12-12T09:05:58.289051Z
- 本报告只汇总本次真实账本指标；没有基线，不宣称效率提升。

## 本次运行指标

| calls | unique_queries | cache_hits | new_eligible | failures |
|---:|---:|---:|---:|---:|
| 5 | 4 | 1 | 2 | 1 |

## 覆盖与边际停止

- `sq-baseline`: saturated=True；未查 query families=[]；zero-gain=True
  - role `problem_context`: covered=True, sources=['synthetic_catalog']
- `sq-comparison`: saturated=True；未查 query families=[]；zero-gain=True
  - role `method_baseline`: covered=True, sources=['synthetic_catalog']
  - role `comparator_outcome`: covered=True, sources=['synthetic_index']

## 失败、降级与恢复

- `evt-001-local` / `a-local`: success, artifact=`artifacts/a-local.json`, sha256=`3cddb30145166be55d6aac502da58281a94e47e5a10dd3891efcd38e52e86b12`, error=null
- `evt-002-cross` / `a-cross`: success, artifact=`artifacts/a-cross.json`, sha256=`4ad711bc80736331514d3c4890a148103133a6f45d553079ade32722c08318cf`, error=null
- `evt-003-rate-limited` / `a-trend`: rate_limited, artifact=`None`, sha256=`None`, error={"message":"Synthetic rate limit for recovery test","retryable":true,"type":"synthetic_http_429"}
- `evt-004-trend-retry` / `a-trend`: success, artifact=`artifacts/a-trend.json`, sha256=`84e61a2507f61551bbf41278a29dfc2921a9f22283937d452bd7c5adc306ea10`, error=null; retry=synthetic 429 cleared after required exponential backoff
- `evt-005-cache-hit` / `a-reuse`: cache_hit, artifact=`artifacts/a-local.json`, sha256=`3cddb30145166be55d6aac502da58281a94e47e5a10dd3891efcd38e52e86b12`, error=null
- `evt-006-constraint` / `a-adjacent`: success, artifact=`artifacts/a-adjacent.json`, sha256=`dc9296880b72cbd6d88a06df406723103e7f56c195a422b3d8db67cfc251058c`, error=null

## 未完成原因 / 限制

- 无；仅表示满足本计划内停止条件，不声称全局穷尽或全局新颖性。

## 预算

```json
{
  "max_calls": 12,
  "research_call_limit": 10,
  "reserve_synthesis_calls": 1,
  "reserve_final_output_calls": 1,
  "research_calls_remaining": 5,
  "total_calls_remaining": 7,
  "research_exhausted": false
}
```
