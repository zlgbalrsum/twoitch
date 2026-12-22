# 자동 생성 · 손으로 고치지 않아요
import datetime as _dt
import json as _json

SHARED = _json.loads(r'''{
 "models": [
  {"id":"gpt-6.3-astra","provider":"openai","kind":"chat","price":[{"input":8,"cacheRead":0.4,"cacheWrite":10,"cacheWriteLong":20,"output":40,"long":{"above":272000,"inputX":2,"outputX":1.5},"tiers":{"fast":2}}],"cache":{"min":1024},"think":{"levels":["low","medium","high","xhigh","max"],"default":"medium"}},
  {"id":"gpt-6.2-astra","provider":"openai","kind":"chat","price":[{"input":8,"cacheRead":0.4,"cacheWrite":10,"cacheWriteLong":20,"output":40,"long":{"above":272000,"inputX":2,"outputX":1.5},"tiers":{"fast":2,"ultrafast":3},"tiersFrom":{"2027-03-01":{"ultrafast":6}}}],"cache":{"min":1024},"think":{"levels":["low","medium","high","xhigh","max"],"default":"medium"}},
  {"id":"gpt-6.2-sol","provider":"openai","kind":"chat","price":[{"input":2,"cacheRead":0.1,"cacheWrite":2.5,"cacheWriteLong":5,"output":10,"long":{"above":272000,"inputX":2,"outputX":1.5},"tiers":{"fast":2,"ultrafast":3},"tiersFrom":{"2027-03-01":{"ultrafast":6}}}],"cache":{"min":1024},"think":{"levels":["low","medium","high","xhigh","max"],"default":"medium"}},
  {"id":"gpt-6.1-terra","provider":"openai","kind":"chat","price":[{"input":1,"cacheRead":0.05,"cacheWrite":1.25,"cacheWriteLong":2.5,"output":5,"long":{"above":272000,"inputX":2,"outputX":1.5},"tiers":{"fast":2,"flex":0.5}}],"cache":{"min":1024}},
  {"id":"gpt-6.1-sol","provider":"openai","kind":"chat","price":[{"input":2,"cacheRead":0.1,"cacheWrite":2.5,"cacheWriteLong":5,"output":10,"long":{"above":272000,"inputX":2,"outputX":1.5},"tiers":{"fast":2,"flex":0.5,"ultrafast":6}}],"cache":{"min":1024},"think":{"levels":["low","medium","high","xhigh","max"],"default":"medium"}},
  {"id":"gpt-6-astra","provider":"openai","kind":"chat","price":[{"input":10,"cacheRead":1,"cacheWrite":12.5,"cacheWriteLong":25,"output":50,"long":{"above":272000,"inputX":2,"outputX":1.5},"tiers":{"fast":2,"flex":0.5,"ultrafast":6}}],"cache":{"min":1024},"think":{"levels":["low","medium","high","xhigh","max"],"default":"medium"}},
  {"id":"gpt-6-sol","provider":"openai","kind":"chat","price":[{"input":2,"cacheRead":0.2,"cacheWrite":2.5,"cacheWriteLong":5,"output":10,"long":{"above":272000,"inputX":2,"outputX":1.5},"tiers":{"fast":2,"flex":0.5}}],"cache":{"min":1024}},
  {"id":"gpt-6-luna","provider":"openai","kind":"chat","price":[{"input":0.1,"cacheRead":0.01,"cacheWrite":0.125,"cacheWriteLong":0.25,"output":0.5,"long":{"above":272000,"inputX":2,"outputX":1.5},"tiers":{"fast":2,"flex":0.5}}],"cache":{"min":1024}},
  {"id":"gpt-5.6-sol","provider":"openai","kind":"chat","price":[{"input":5,"cacheRead":0.5,"cacheWrite":6.25,"cacheWriteLong":12.5,"output":30,"long":{"above":272000,"inputX":2,"outputX":1.5},"tiers":{"fast":2,"flex":0.5}}],"cache":{"min":1024},"think":{"levels":["none","low","medium","high","xhigh","max"],"default":"medium"}},
  {"id":"gpt-5.6-terra","provider":"openai","kind":"chat","price":[{"input":2,"cacheRead":0.2,"cacheWrite":2.5,"cacheWriteLong":5,"output":12,"long":{"above":272000,"inputX":2,"outputX":1.5},"tiers":{"fast":2,"flex":0.5}}],"cache":{"min":1024},"think":{"levels":["none","low","medium","high","xhigh","max"],"default":"medium"}},
  {"id":"gpt-5.6-luna","provider":"openai","kind":"chat","price":[{"input":0.2,"cacheRead":0.02,"cacheWrite":0.25,"cacheWriteLong":0.5,"output":1.2,"long":{"above":272000,"inputX":2,"outputX":1.5},"tiers":{"fast":2,"flex":0.5}}],"cache":{"min":1024},"think":{"levels":["none","low","medium","high","xhigh","max"],"default":"medium"}},
  {"id":"gpt-5.5","provider":"openai","kind":"chat","price":[{"input":5,"cacheRead":0.5,"output":30,"long":{"above":272000,"inputX":2,"outputX":1.5},"tierRows":{"flex":[2.5,0.25,null,15,5,0.5,null,22.5],"fast":[12.5,1.25,null,75,null,null,null,null]}}],"cache":{"min":1024}},
  {"id":"gpt-5.5-pro","provider":"openai","kind":"chat","price":[{"input":30,"output":180,"long":{"above":272000,"inputX":2,"outputX":1.5},"tierRows":{"flex":[15,null,null,90,null,null,null,null]}}],"cache":{"min":1024}},
  {"id":"gpt-5.4","provider":"openai","kind":"chat","price":[{"input":2.5,"cacheRead":0.25,"output":15,"long":{"above":272000,"inputX":2,"outputX":1.5},"tierRows":{"flex":[1.25,0.13,null,7.5,2.5,0.25,null,11.25],"fast":[5,0.5,null,30,null,null,null,null]}}],"cache":{"min":1024}},
  {"id":"gpt-5.4-pro","provider":"openai","kind":"chat","price":[{"input":30,"output":180,"long":{"above":272000,"inputX":2,"outputX":1.5},"tierRows":{"flex":[15,null,null,90,30,null,null,135]}}],"cache":{"min":1024}},
  {"id":"gpt-5.4-mini","provider":"openai","kind":"chat","price":[{"input":0.75,"cacheRead":0.075,"output":4.5,"tierRows":{"flex":[0.375,0.0375,null,2.25,null,null,null,null],"fast":[1.5,0.15,null,9,null,null,null,null]}}],"cache":{"min":1024}},
  {"id":"gpt-5.4-nano","provider":"openai","kind":"chat","ends":"2027-04-01","replacedBy":"gpt-6-luna","price":[{"input":0.2,"cacheRead":0.02,"output":1.25,"tierRows":{"flex":[0.1,0.01,null,0.625,null,null,null,null]}}],"cache":{"min":1024}},
  {"id":"gpt-4o-mini","provider":"openai","kind":"chat","ends":"2027-01-14","replacedBy":"gpt-6-luna","price":[{"input":0.15,"cacheRead":0.075,"output":0.6,"tierRows":{"fast":[0.25,0.125,null,1,null,null,null,null]}}],"cache":{"min":1024}},
  {"id":"gpt-4.1-mini","provider":"openai","kind":"chat","ends":"2027-01-14","replacedBy":"gpt-6-luna","price":[{"input":0.4,"cacheRead":0.1,"output":1.6,"tierRows":{"fast":[0.7,0.175,null,2.8,null,null,null,null]}}],"cache":{"min":1024}},
  {"id":"gpt-5.2","provider":"openai","kind":"chat","price":[{"input":1.75,"cacheRead":0.175,"output":14,"tierRows":{"flex":[0.875,0.0875,null,7,null,null,null,null],"fast":[3.5,0.35,null,28,null,null,null,null]}}],"cache":{"min":1024}},
  {"id":"gpt-5.2-pro","provider":"openai","kind":"chat","price":[{"input":21,"output":168}],"cache":{"min":1024}},
  {"id":"gpt-5.1","provider":"openai","kind":"chat","ends":"2027-04-01","replacedBy":"gpt-6.2-sol","price":[{"input":1.25,"cacheRead":0.125,"output":10,"tierRows":{"flex":[0.625,0.0625,null,5,null,null,null,null],"fast":[2.5,0.25,null,20,null,null,null,null]}}],"cache":{"min":1024}},
  {"id":"gpt-5","provider":"openai","kind":"chat","ends":"2026-12-11","replacedBy":"gpt-6.2-sol","price":[{"input":1.25,"cacheRead":0.125,"output":10,"tierRows":{"flex":[0.625,0.0625,null,5,null,null,null,null],"fast":[2.5,0.25,null,20,null,null,null,null]}}],"cache":{"min":1024}},
  {"id":"gpt-5-mini","provider":"openai","kind":"chat","ends":"2026-12-11","replacedBy":"gpt-6.1-terra","price":[{"input":0.25,"cacheRead":0.025,"output":2,"tierRows":{"flex":[0.125,0.0125,null,1,null,null,null,null],"fast":[0.45,0.045,null,3.6,null,null,null,null]}}],"cache":{"min":1024}},
  {"id":"gpt-5-nano","provider":"openai","kind":"chat","ends":"2026-12-11","replacedBy":"gpt-6-luna","price":[{"input":0.05,"cacheRead":0.005,"output":0.4,"tierRows":{"flex":[0.025,0.0025,null,0.2,null,null,null,null]}}],"cache":{"min":1024}},
  {"id":"gpt-5-pro","provider":"openai","kind":"chat","ends":"2026-12-11","replacedBy":"gpt-6.2-sol","price":[{"input":15,"output":120}],"cache":{"min":1024}},
  {"id":"gpt-4.1","provider":"openai","kind":"chat","ends":"2027-01-14","replacedBy":"gpt-6-luna","price":[{"input":2,"cacheRead":0.5,"output":8,"tierRows":{"fast":[3.5,0.875,null,14,null,null,null,null]}}],"cache":{"min":1024}},
  {"id":"gpt-4.1-nano","provider":"openai","kind":"chat","ends":"2026-10-23","replacedBy":"gpt-5.6-luna","price":[{"input":0.1,"cacheRead":0.025,"output":0.4,"tierRows":{"fast":[0.2,0.05,null,0.8,null,null,null,null]}}],"cache":{"min":1024}},
  {"id":"gpt-4o","provider":"openai","kind":"chat","ends":"2027-01-14","replacedBy":"gpt-6-luna","price":[{"input":2.5,"cacheRead":1.25,"output":10,"tierRows":{"fast":[4.25,2.125,null,17,null,null,null,null]}}],"cache":{"min":1024}},
  {"id":"gpt-4o-2024-05-13","provider":"openai","kind":"chat","ends":"2026-10-23","replacedBy":"gpt-5.6-sol","price":[{"input":5,"output":15,"tierRows":{"fast":[8.75,null,null,26.25,null,null,null,null]}}],"cache":{"min":1024}},
  {"id":"o1","provider":"openai","kind":"chat","ends":"2026-10-23","replacedBy":"gpt-5.6-sol","price":[{"input":15,"cacheRead":7.5,"output":60}],"cache":{"min":1024}},
  {"id":"o1-pro","provider":"openai","kind":"chat","ends":"2026-10-23","replacedBy":"gpt-5.6-sol","price":[{"input":150,"output":600}],"cache":{"min":1024}},
  {"id":"o3-pro","provider":"openai","kind":"chat","ends":"2026-12-11","replacedBy":"gpt-6.2-sol","price":[{"input":20,"output":80}],"cache":{"min":1024}},
  {"id":"o3","provider":"openai","kind":"chat","ends":"2026-12-11","replacedBy":"gpt-6.2-sol","price":[{"input":2,"cacheRead":0.5,"output":8,"tierRows":{"flex":[1,0.25,null,4,null,null,null,null],"fast":[3.5,0.875,null,14,null,null,null,null]}}],"cache":{"min":1024}},
  {"id":"o4-mini","provider":"openai","kind":"chat","ends":"2026-10-23","replacedBy":"gpt-5.6-terra","price":[{"input":1.1,"cacheRead":0.275,"output":4.4,"tierRows":{"flex":[0.55,0.138,null,2.2,null,null,null,null],"fast":[2,0.5,null,8,null,null,null,null]}}],"cache":{"min":1024}},
  {"id":"o3-mini","provider":"openai","kind":"chat","ends":"2026-10-23","replacedBy":"gpt-5.6-sol","price":[{"input":1.1,"cacheRead":0.55,"output":4.4}],"cache":{"min":1024}},
  {"id":"gpt-4-turbo-2024-04-09","provider":"openai","kind":"chat","ends":"2026-10-23","replacedBy":"gpt-5.6-sol","price":[{"input":10,"output":30}]},
  {"id":"gpt-4-0613","provider":"openai","kind":"chat","ends":"2026-10-23","replacedBy":"gpt-5.6-sol","price":[{"input":30,"output":60}]},
  {"id":"gpt-3.5-turbo","provider":"openai","kind":"chat","ends":"2026-10-23","price":[{"input":0.5,"output":1.5}]},
  {"id":"gpt-3.5-turbo-0125","provider":"openai","kind":"chat","ends":"2026-10-23","replacedBy":"gpt-5.6-terra","price":[{"input":0.5,"output":1.5}]},
  {"id":"gpt-3.5-turbo-1106","provider":"openai","kind":"chat","ends":"2026-09-28","replacedBy":"gpt-5.6-terra","price":[{"input":1,"output":2}]},
  {"id":"gpt-3.5-turbo-instruct","provider":"openai","kind":"chat","ends":"2026-09-28","replacedBy":"gpt-5.6-terra","price":[{"input":1.5,"output":2}]},
  {"id":"chat-latest","provider":"openai","kind":"chat","price":[{"input":5,"cacheRead":0.5,"output":30}]},
  {"id":"gpt-5.3-codex","provider":"openai","kind":"chat","ends":"2027-04-01","replacedBy":"gpt-6.2-sol","price":[{"input":1.75,"cacheRead":0.175,"output":14,"tierRows":{"fast":[3.5,0.35,null,28,null,null,null,null]}}],"cache":{"min":1024}},
  {"id":"text-embedding-3-small","provider":"openai","kind":"chat","price":[{"input":0.02,"output":0}]},
  {"id":"text-embedding-3-large","provider":"openai","kind":"chat","price":[{"input":0.13,"output":0}]},
  {"id":"text-embedding-ada-002","provider":"openai","kind":"chat","price":[{"input":0.1,"output":0}]},
  {"id":"gpt-4","provider":"openai","kind":"chat","ends":"2026-10-23"},
  {"id":"gpt-4-turbo","provider":"openai","kind":"chat","ends":"2026-10-23"},
  {"id":"gemini-4-carbon","provider":"gemini","kind":"chat","cache":{"min":4096,"explicit":false,"writeFrom":{"2027-01-12":1.25}},"think":{"levels":["low","medium","high"],"default":"medium"},"price":[{"input":4,"output":20,"cacheRead":0.2}]},
  {"id":"gemini-4-neon","provider":"gemini","kind":"chat","cache":{"min":4096,"explicit":false,"writeFrom":{"2027-01-12":1.25}},"think":{"levels":["low","medium","high","xhigh"],"default":"high"},"price":[{"input":3,"output":15,"cacheRead":0.15}]},
  {"id":"gemini-4-hydrogen","provider":"gemini","kind":"chat","cache":{"min":4096,"explicit":false,"writeFrom":{"2027-01-12":1.25}},"think":{"levels":["low","medium","high","xhigh"],"default":"high"},"price":[{"input":1.5,"output":7.5,"cacheRead":0.075}]},
  {"id":"gemini-helium","provider":"gemini","kind":"chat","cache":{"min":4096,"explicit":false,"writeFrom":{"2027-01-12":1.25}},"think":{"levels":["minimal","low","medium","high","xhigh"],"default":"high"},"price":[{"input":1.5,"output":7.5,"cacheRead":0.075}]},
  {"id":"gemini-3.8-flash","provider":"gemini","kind":"chat","cache":{"min":4096},"think":{"levels":["low","medium","high"],"default":"medium"},"price":[{"input":0.75,"output":3.75,"cacheRead":0.075,"until":"2026-12-31"},{"input":1.5,"output":7.5,"cacheRead":0.15,"from":"2027-01-01"}]},
  {"id":"gemini-3.6-flash","provider":"gemini","kind":"chat","cache":{"min":4096},"think":{"levels":["minimal","low","medium","high"],"default":"medium"},"price":[{"input":0.75,"output":3.75,"cacheRead":0.075,"until":"2026-12-31"},{"input":1.5,"output":7.5,"cacheRead":0.15,"from":"2027-01-01"}]},
  {"id":"gemini-3.5-flash-lite","provider":"gemini","kind":"chat","think":{"levels":["minimal","low","medium","high"],"default":"minimal"},"price":[{"input":0.3,"output":2.5,"cacheRead":0.03}]},
  {"id":"gemini-3.1-pro-preview","provider":"gemini","kind":"chat","cache":{"min":4096},"think":{"levels":["low","medium","high"],"default":"high"},"price":[{"input":2,"output":12,"cacheRead":0.2,"long":{"above":200000,"input":4,"output":18,"cacheRead":0.4}}]},
  {"id":"gemini-3.1-flash-lite","provider":"gemini","kind":"chat","ends":"2027-05-07","think":{"levels":["minimal","low","medium","high"],"default":"minimal"},"price":[{"input":0.25,"output":1.5,"cacheRead":0.025}]},
  {"id":"gemini-3-flash-preview","provider":"gemini","kind":"chat","think":{"levels":["minimal","low","medium","high"],"default":"high"},"price":[{"input":0.5,"output":3,"cacheRead":0.05}]},
  {"id":"gemini-2.5-flash-lite","provider":"gemini","kind":"chat","cache":{"min":2048},"think":{"budget":{"min":512,"max":24576,"off":0,"auto":-1}},"price":[{"input":0.1,"output":0.4,"cacheRead":0.01}]},
  {"id":"gemini-4-argon","provider":"gemini","kind":"chat","ends":"2026-12-15","replacedBy":"gemini-4-carbon","autoRedirect":true,"price":[{"input":4,"output":20,"cacheRead":0.2}],"cache":{"min":4096,"explicit":false}},
  {"id":"gemini-3.7-flash","provider":"gemini","kind":"chat","redirected":true,"replacedBy":"gemini-3.8-flash","autoRedirect":true,"price":[{"input":0.75,"output":3.75,"cacheRead":0.075,"until":"2026-12-31"},{"input":1.5,"output":7.5,"cacheRead":0.15,"from":"2027-01-01","unconfirmed":true}]},
  {"id":"gemini-3.5-flash","provider":"gemini","kind":"chat","redirected":true,"replacedBy":"gemini-3.6-flash","autoRedirect":true},
  {"id":"gemini-2.5-pro","provider":"gemini","kind":"chat","ends":"2026-12-01","replacedBy":"gemini-3.8-flash","autoRedirect":true},
  {"id":"gemini-2.5-flash","provider":"gemini","kind":"chat","ends":"2026-12-01","replacedBy":"gemini-3.5-flash-lite","autoRedirect":true},
  {"id":"gemini-2.0-flash","provider":"gemini","kind":"chat","ends":"2026-06-01","replacedBy":"gemini-3.5-flash-lite"},
  {"id":"gemini-2.0-flash-lite","provider":"gemini","kind":"chat","ends":"2026-06-01","replacedBy":"gemini-3.5-flash-lite"},
  {"id":"gemini-3-pro-preview","provider":"gemini","kind":"chat","ends":"2026-03-09","replacedBy":"gemini-3.1-pro-preview"},
  {"id":"gemini-3.1-pro","provider":"gemini","kind":"chat","wrongName":true,"replacedBy":"gemini-3.1-pro-preview"},
  {"id":"gemini-embedding-001","provider":"gemini","kind":"embed","ends":"2028-05-14","replacedBy":"gemini-embedding-2"},
  {"id":"text-embedding-004","provider":"gemini","kind":"embed","ends":"2026-01-14","replacedBy":"gemini-embedding-2"},
  {"id":"claude-fable-5-2","provider":"claude","kind":"chat","price":[{"input":8,"cacheRead":0.2,"cacheWrite":10,"cacheWriteLong":16,"output":40}],"cache":{"min":512},"think":{"noDisable":true}},
  {"id":"claude-mythos-5-2","provider":"claude","kind":"chat","price":[{"input":8,"cacheRead":0.2,"cacheWrite":10,"cacheWriteLong":16,"output":40}],"cache":{"min":512},"think":{"noDisable":true}},
  {"id":"claude-fable-5-1","provider":"claude","kind":"chat","price":[{"input":10,"cacheRead":0.25,"cacheWrite":12.5,"cacheWriteLong":20,"output":50}],"cache":{"min":512},"think":{"noDisable":true}},
  {"id":"claude-mythos-5-1","provider":"claude","kind":"chat","price":[{"input":10,"cacheRead":0.25,"cacheWrite":12.5,"cacheWriteLong":20,"output":50}],"cache":{"min":512},"think":{"noDisable":true}},
  {"id":"claude-fable-5","provider":"claude","kind":"chat","price":[{"input":10,"cacheRead":1,"cacheWrite":12.5,"cacheWriteLong":20,"output":50}],"cache":{"min":512},"think":{"noDisable":true}},
  {"id":"claude-mythos-5","provider":"claude","kind":"chat","price":[{"input":10,"cacheRead":1,"cacheWrite":12.5,"cacheWriteLong":20,"output":50}],"cache":{"min":512},"think":{"noDisable":true}},
  {"id":"claude-opus-5-6","provider":"claude","kind":"chat","price":[{"input":4,"cacheRead":0.2,"cacheWrite":5,"cacheWriteLong":8,"output":20}],"cache":{"min":512},"think":{"levels":["low","medium","high","xhigh","max"],"default":"medium","noDisable":true}},
  {"id":"claude-opus-5-5","provider":"claude","kind":"chat","price":[{"input":4,"cacheRead":0.2,"cacheWrite":5,"cacheWriteLong":8,"output":20}],"cache":{"min":512},"think":{"levels":["low","medium","high","xhigh","max"],"default":"medium","noDisable":true}},
  {"id":"claude-opus-5","provider":"claude","kind":"chat","price":[{"input":5,"cacheRead":0.5,"cacheWrite":6.25,"cacheWriteLong":10,"output":25}],"cache":{"min":512}},
  {"id":"claude-opus-4-8","provider":"claude","kind":"chat","price":[{"input":5,"cacheRead":0.5,"cacheWrite":6.25,"cacheWriteLong":10,"output":25}],"cache":{"min":1024}},
  {"id":"claude-opus-4-7","provider":"claude","kind":"chat","price":[{"input":5,"cacheRead":0.5,"cacheWrite":6.25,"cacheWriteLong":10,"output":25}],"cache":{"min":2048}},
  {"id":"claude-opus-4-6","provider":"claude","kind":"chat","price":[{"input":5,"cacheRead":0.5,"cacheWrite":6.25,"cacheWriteLong":10,"output":25}],"cache":{"min":4096}},
  {"id":"claude-opus-4-5","provider":"claude","kind":"chat","ends":"2027-01-22","replacedBy":"claude-opus-5-6","price":[{"input":5,"cacheRead":0.5,"cacheWrite":6.25,"cacheWriteLong":10,"output":25}],"cache":{"min":4096}},
  {"id":"claude-opus-4-1","provider":"claude","kind":"chat","ends":"2026-08-05","replacedBy":"claude-opus-5-6","price":[{"input":15,"cacheRead":1.5,"cacheWrite":18.75,"cacheWriteLong":30,"output":75}],"cache":{"min":1024}},
  {"id":"claude-opus-4","provider":"claude","kind":"chat","ends":"2026-06-15","replacedBy":"claude-opus-5-6","price":[{"input":15,"cacheRead":1.5,"cacheWrite":18.75,"cacheWriteLong":30,"output":75}]},
  {"id":"claude-sonnet-5-6","provider":"claude","kind":"chat","price":[{"input":2,"cacheRead":0.1,"cacheWrite":2.5,"cacheWriteLong":4,"output":10}],"cache":{"min":512},"think":{"levels":["low","medium","high","xhigh","max"],"default":"medium","noDisable":true}},
  {"id":"claude-sonnet-5-5","provider":"claude","kind":"chat","price":[{"input":2,"cacheRead":0.1,"cacheWrite":2.5,"cacheWriteLong":4,"output":10}],"cache":{"min":512},"think":{"noDisable":true}},
  {"id":"claude-sonnet-5","provider":"claude","kind":"chat","price":[{"input":2,"cacheRead":0.2,"cacheWrite":2.5,"cacheWriteLong":4,"output":10}],"cache":{"min":1024}},
  {"id":"claude-sonnet-4-6","provider":"claude","kind":"chat","price":[{"input":3,"cacheRead":0.3,"cacheWrite":3.75,"cacheWriteLong":6,"output":15}],"cache":{"min":1024}},
  {"id":"claude-sonnet-4-5","provider":"claude","kind":"chat","ends":"2026-11-30","replacedBy":"claude-sonnet-5-6","price":[{"input":3,"cacheRead":0.3,"cacheWrite":3.75,"cacheWriteLong":6,"output":15}]},
  {"id":"claude-sonnet-4","provider":"claude","kind":"chat","ends":"2026-06-15","replacedBy":"claude-sonnet-5-6","price":[{"input":3,"cacheRead":0.3,"cacheWrite":3.75,"cacheWriteLong":6,"output":15}]},
  {"id":"claude-haiku-5-5","provider":"claude","kind":"chat","price":[{"input":0.1,"cacheRead":0.01,"cacheWrite":0.125,"cacheWriteLong":0.2,"output":0.5,"long":{"above":100000,"input":0.5,"cacheRead":0.05,"cacheWrite":0.625,"cacheWriteLong":1,"output":2.5}}],"cache":{"min":512},"think":{"levels":["low","medium","high","xhigh","max"],"default":"medium"}},
  {"id":"claude-haiku-4-5","provider":"claude","kind":"chat","price":[{"input":1,"cacheRead":0.1,"cacheWrite":1.25,"cacheWriteLong":2,"output":5}],"cache":{"min":4096}},
  {"id":"claude-3-5-haiku","provider":"claude","kind":"chat","ends":"2026-02-19","replacedBy":"claude-haiku-5-5","price":[{"input":0.8,"cacheRead":0.08,"cacheWrite":1,"cacheWriteLong":1.6,"output":4}]},
  {"id":"deepseek-flash","provider":"deepseek","kind":"chat","price":[{"input":0.15,"output":0.6,"cacheRead":0.003,"peakX":2}]},
  {"id":"deepseek-v4-pro","provider":"deepseek","kind":"chat","price":[{"input":0.66,"output":1.98,"cacheRead":0.022,"peakX":2}]},
  {"id":"deepseek-chat","provider":"deepseek","kind":"chat","notListed":true,"replacedBy":"deepseek-flash"},
  {"id":"deepseek-reasoner","provider":"deepseek","kind":"chat","notListed":true,"replacedBy":"deepseek-v4-pro"}
 ],
 "defaults": {
  "chat": {
   "openai": {
    "cheap": "gpt-6-luna",
    "standard": "gpt-6.1-terra",
    "best": "gpt-6.2-sol",
    "suggest": [
     "gpt-6.1-terra",
     "gpt-6-luna",
     "gpt-6.2-sol",
     "gpt-6.3-astra"
    ]
   },
   "claude": {
    "cheap": "claude-haiku-5-5",
    "standard": "claude-sonnet-5-6",
    "best": "claude-opus-5-6",
    "suggest": [
     "claude-sonnet-5-6",
     "claude-opus-5-6",
     "claude-haiku-5-5",
     "claude-fable-5-2"
    ]
   },
   "gemini": {
    "cheap": "gemini-3.5-flash-lite",
    "standard": "gemini-3.8-flash",
    "best": "gemini-4-neon",
    "suggest": [
     "gemini-3.8-flash",
     "gemini-4-neon",
     "gemini-4-hydrogen",
     "gemini-4-carbon",
     "gemini-3.6-flash",
     "gemini-3.5-flash-lite",
     "gemini-3.1-pro-preview"
    ]
   },
   "deepseek": {
    "cheap": "deepseek-flash",
    "standard": "deepseek-flash",
    "best": "deepseek-v4-pro",
    "suggest": [
     "deepseek-flash",
     "deepseek-v4-pro"
    ]
   }
  },
  "others": {
   "openrouter": "openai/gpt-6-luna",
   "xai": "grok-4.7",
   "mistralai": "mistral-small-latest",
   "groq": "openai/gpt-oss-120b",
   "cohere": "command-a-plus-05-2026"
  },
  "voice": {
   "elevenlabs": "eleven_v4",
   "elevenlabs-design": "eleven_ttv_v4",
   "minimax": "speech-2.8-hd",
   "gemini": "gemini-3.8-flash-tts",
   "openai": null
  },
  "image": {
   "openai": "gpt-image-2.6-flare",
   "gemini": "gemini-nano-banana-3",
   "novelai": "nai-diffusion-5-full"
  }
 },
 "voices": [
  {"id":"eleven_v4","provider":"elevenlabs","name":"Eleven v4","maxChars":100000},
  {"id":"eleven_v4_turbo","provider":"elevenlabs","name":"Eleven v4 Turbo"},
  {"id":"eleven_v3","provider":"elevenlabs","name":"Eleven v3","maxChars":5000},
  {"id":"eleven_v3_conversational","provider":"elevenlabs","name":"Eleven v3 대화"},
  {"id":"eleven_multilingual_v2","provider":"elevenlabs","name":"Multilingual v2","maxChars":10000},
  {"id":"eleven_flash_v2_5","provider":"elevenlabs","name":"Flash v2.5","maxChars":40000},
  {"id":"eleven_flash_v2","provider":"elevenlabs","name":"Flash v2","maxChars":30000},
  {"id":"eleven_turbo_v2_5","provider":"elevenlabs","redirected":true,"replacedBy":"eleven_flash_v2_5"},
  {"id":"eleven_turbo_v2","provider":"elevenlabs","redirected":true,"replacedBy":"eleven_flash_v2"},
  {"id":"eleven_ttv_v4","provider":"elevenlabs","use":"design","name":"목소리 디자인 v4"},
  {"id":"eleven_ttv_v3","provider":"elevenlabs","use":"design","name":"목소리 디자인 v3"},
  {"id":"eleven_multilingual_ttv_v2","provider":"elevenlabs","use":"design"},
  {"id":"music_v1","provider":"elevenlabs","use":"music","ends":"2027-01-31","replacedBy":"music_v2_5"},
  {"id":"eleven_text_to_sound_v2","provider":"elevenlabs","use":"sound","ends":"2027-03-01","replacedBy":"eleven_text_to_sound_v3"},
  {"id":"speech-2.8-hd","provider":"minimax","name":"2.8 HD","usdPerMillionChars":100},
  {"id":"speech-2.8-turbo","provider":"minimax","name":"2.8 Turbo","usdPerMillionChars":60},
  {"id":"speech-2.6-hd","provider":"minimax","old":true},
  {"id":"speech-2.6-turbo","provider":"minimax","old":true},
  {"id":"speech-02-hd","provider":"minimax","old":true},
  {"id":"speech-02-turbo","provider":"minimax","old":true},
  {"id":"speech-01-hd","provider":"minimax","old":true},
  {"id":"speech-01-turbo","provider":"minimax","old":true},
  {"id":"gemini-3.8-flash-tts","provider":"gemini","name":"Gemini 3.8 Flash TTS","price":[{"until":"2026-12-31","input":0.5,"output":9},{"from":"2027-01-01","input":1,"output":18}]},
  {"id":"gemini-3.8-flash-lite-tts","provider":"gemini","name":"Gemini 3.8 Flash-Lite TTS","price":[{"until":"2026-12-31","input":0.5,"output":6},{"from":"2027-01-01","input":1,"output":12}]},
  {"id":"gemini-3.1-flash-tts-preview","provider":"gemini","ends":"2027-01-30","replacedBy":"gemini-3.8-flash-tts","price":[{"input":1,"output":20}]},
  {"id":"gemini-2.5-flash-preview-tts","provider":"gemini","ends":"2027-01-30","replacedBy":"gemini-3.8-flash-lite-tts","price":[{"input":0.5,"output":10}]},
  {"id":"gemini-2.5-pro-preview-tts","provider":"gemini","ends":"2027-01-30","replacedBy":"gemini-3.8-flash-tts","price":[{"input":1,"output":20}]},
  {"id":"gpt-4o-mini-tts","provider":"openai","ends":"2027-01-06","price":[{"input":0.6,"output":12}]},
  {"id":"gpt-4o-mini-tts-2025-12-15","provider":"openai","ends":"2027-01-06","price":[{"input":0.6,"output":12}]},
  {"id":"gpt-4o-mini-tts-2025-03-20","provider":"openai","ends":"2027-01-06","price":[{"input":0.6,"output":12}]},
  {"id":"tts-1","provider":"openai","ends":"2027-01-06","usdPerMillionChars":15},
  {"id":"tts-1-hd","provider":"openai","ends":"2027-01-06","usdPerMillionChars":30},
  {"id":"whisper-1","provider":"openai","use":"listen","ends":"2027-02-26","replacedBy":"gpt-transcribe"},
  {"id":"gpt-4o-transcribe","provider":"openai","use":"listen","ends":"2027-02-26","replacedBy":"gpt-transcribe"}
 ],
 "providers": {
  "openai": {
   "base": "https://api.openai.com/v1",
   "auth": "Authorization: Bearer",
   "usage": {
    "input": "input_tokens",
    "output": "output_tokens",
    "cacheRead": "input_tokens_details.cached_tokens",
    "cacheWrite": "input_tokens_details.cache_write_tokens",
    "cacheWriteShort": "input_tokens_details.cache_write_tokens_details.ttl_30m_tokens",
    "cacheWriteLong": "input_tokens_details.cache_write_tokens_details.ttl_12h_tokens",
    "thinking": "output_tokens_details.reasoning_tokens"
   },
   "usageChat": {
    "input": "prompt_tokens",
    "output": "completion_tokens",
    "cacheRead": "prompt_tokens_details.cached_tokens",
    "thinking": "completion_tokens_details.reasoning_tokens"
   },
   "think": {
    "responses": "reasoning.effort",
    "chat": "reasoning_effort"
   },
   "cacheTtl": {
    "field": "prompt_cache_options.ttl",
    "values": [
     "30m",
     "12h"
    ],
    "default": "30m"
   }
  },
  "claude": {
   "base": "https://api.anthropic.com/v1",
   "auth": "x-api-key",
   "usage": {
    "input": "input_tokens",
    "output": "output_tokens",
    "cacheRead": "cache_read_input_tokens",
    "cacheWrite": "cache_creation_input_tokens",
    "cacheWriteShort": "cache_creation.ephemeral_5m_input_tokens",
    "cacheWriteLong": "cache_creation.ephemeral_1h_input_tokens"
   },
   "think": {
    "messages": "output_config.effort"
   },
   "version": "2026-10-21"
  },
  "gemini": {
   "base": "https://generativelanguage.googleapis.com/v1beta",
   "auth": "x-goog-api-key",
   "usage": {
    "input": "usageMetadata.promptTokenCount",
    "output": "usageMetadata.candidatesTokenCount",
    "cacheRead": "usageMetadata.cachedContentTokenCount",
    "thinking": "usageMetadata.thoughtsTokenCount"
   },
   "think": {
    "generateContent": "generationConfig.thinkingConfig.thinkingLevel",
    "old": "generationConfig.thinkingConfig.thinkingBudget"
   }
  },
  "vertex": {
   "base": "https://{location}-aiplatform.googleapis.com/v1/projects/{project}/locations/{location}/publishers/google",
   "auth": "Authorization: Bearer",
   "sameAs": "gemini"
  },
  "vertex-express": {
   "base": "https://aiplatform.googleapis.com/v1/publishers/google",
   "auth": "x-goog-api-key",
   "sameAs": "gemini"
  },
  "deepseek": {
   "base": "https://api.deepseek.com",
   "auth": "Authorization: Bearer"
  },
  "elevenlabs": {
   "base": "https://api.elevenlabs.io/v1",
   "auth": "xi-api-key"
  },
  "minimax": {
   "base": "https://api.minimax.io",
   "auth": "Authorization: Bearer"
  },
  "voicevox": {
   "base": "http://127.0.0.1:50021",
   "auth": "없음(내 PC)"
  }
 }
}''')
import re as _re

_ROWS = [*SHARED.get("models", []), *SHARED.get("voices", []), *SHARED.get("images", [])]


def model_info(model_id):
    """모델 한 줄(없으면 None) — 앞의 「만든 곳/」 와 뒤의 날짜, 클로드의 점 표기도 알아봐요"""
    name = _re.sub(r"^models/", "", str(model_id or "").strip())
    name = _re.sub(r"^(?:openai|google|vertex|anthropic|elevenlabs|minimax)/", "", name)
    if name.startswith("claude-"):
        name = _re.sub(r"([0-9])[.]([0-9])", "\\1-\\2", name)
    short = _re.sub(r"-(?:[0-9]{8}|[0-9]{4}-[0-9]{2}-[0-9]{2})$", "", name)
    return next((r for want in (name, short) for r in _ROWS if r["id"] == want), None)


def is_ended(model_id, day=None):
    """그날 이미 못 쓰거나 다른 모델로 넘겨진 이름인가"""
    row = model_info(model_id)
    day = day or _dt.date.today().isoformat()
    return bool(row and (row.get("wrongName") or row.get("notListed") or row.get("redirected") or (row.get("ends") and row["ends"] <= day)))
