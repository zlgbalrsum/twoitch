# 자동 생성 · 손으로 고치지 않아요
import datetime as _dt
import json as _json

SHARED = _json.loads(r'''{
 "ways": {
  "table": {
   "openai": {
    "standard": {
     "send": {
      "service_tier": "default"
     },
     "proof": {
      "path": "service_tier",
      "is": [
       "default"
      ]
     }
    },
    "flex": {
     "x": 0.5,
     "api": [
      "responses",
      "chat"
     ],
     "send": {
      "service_tier": "flex"
     },
     "proof": {
      "path": "service_tier",
      "is": [
       "flex"
      ]
     },
     "stream": true,
     "target": null,
     "busy": [
      {
       "status": 429,
       "code": "flex_unavailable"
      }
     ],
     "ending": true,
     "doc": "https://developers.openai.com/api/docs/guides/flex-processing"
    },
    "win2h": {
     "x": 0.7,
     "api": [
      "responses"
     ],
     "send": {
      "service_tier": "default",
      "background": true,
      "background_options": {
       "completion_window": "2h"
      }
     },
     "proof": null,
     "stream": false,
     "target": [
      0,
      120
     ],
     "poll": true,
     "doc": "https://developers.openai.com/api/docs/guides/background"
    },
    "win8h": {
     "x": 0.6,
     "api": [
      "responses"
     ],
     "send": {
      "service_tier": "default",
      "background": true,
      "background_options": {
       "completion_window": "8h"
      }
     },
     "proof": null,
     "stream": false,
     "target": [
      0,
      480
     ],
     "poll": true,
     "doc": "https://developers.openai.com/api/docs/guides/background"
    },
    "batch": {
     "x": 0.5,
     "api": [
      "batches"
     ],
     "proof": null,
     "stream": false,
     "target": [
      0,
      1440
     ],
     "poll": true,
     "doc": "https://developers.openai.com/api/docs/guides/batch"
    }
   },
   "gemini": {
    "standard": {
     "send": {
      "service_tier": "standard"
     },
     "proof": {
      "path": "usageMetadata.serviceTier",
      "is": [
       "standard"
      ]
     }
    },
    "flex": {
     "x": 0.5,
     "api": [
      "generateContent",
      "interactions"
     ],
     "send": {
      "service_tier": "flex"
     },
     "proof": {
      "path": "usageMetadata.serviceTier",
      "header": "x-gemini-service-tier",
      "interactions": "service_tier",
      "is": [
       "flex"
      ]
     },
     "stream": true,
     "target": [
      1,
      15
     ],
     "busy": [
      {
       "status": 503
      },
      {
       "status": 429
      }
     ],
     "doc": "https://aistudio.google.com/docs/flex-inference"
    },
    "batch": {
     "x": 0.5,
     "api": [
      "batchGenerateContent"
     ],
     "proof": null,
     "stream": false,
     "target": [
      0,
      1440
     ],
     "poll": true,
     "doc": "https://aistudio.google.com/docs/batch-api"
    }
   },
   "vertex": {
    "standard": {
     "send": {},
     "proof": {
      "path": "usageMetadata.trafficType",
      "is": [
       "ON_DEMAND"
      ]
     }
    },
    "flex": {
     "x": 0.5,
     "api": [
      "generateContent"
     ],
     "location": "global",
     "headers": {
      "X-Vertex-AI-LLM-Shared-Request-Type": "flex",
      "X-Vertex-AI-LLM-Request-Type": "shared"
     },
     "proof": {
      "path": "usageMetadata.trafficType",
      "is": [
       "ON_DEMAND_FLEX"
      ]
     },
     "stream": true,
     "target": [
      0,
      30
     ],
     "busy": [
      {
       "status": 503
      },
      {
       "status": 429
      }
     ],
     "doc": "https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/flex-paygo"
    },
    "deferred": {
     "x": 0.5,
     "api": [
      "interactions"
     ],
     "location": "global",
     "login": true,
     "send": {
      "service_tier": "deferred",
      "background": true,
      "store": true
     },
     "proof": {
      "path": "service_tier",
      "is": [
       "deferred"
      ]
     },
     "stream": false,
     "target": [
      0,
      1440
     ],
     "poll": true,
     "doc": "https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/deferred-tier"
    }
   },
   "claude": {
    "standard": {
     "send": {},
     "proof": null
    },
    "batch": {
     "x": 0.5,
     "api": [
      "messages/batches"
     ],
     "proof": {
      "path": "usage.service_tier",
      "is": [
       "batch"
      ]
     },
     "stream": false,
     "target": [
      0,
      1440
     ],
     "poll": true,
     "doc": "https://platform.claude.com/docs/en/build-with-claude/batch-processing"
    }
   },
   "checked": "2026-12-23"
  },
  "speed": {
   "mode": "cheap",
   "choices": [
    "standard",
    "flex",
    "batch",
    "deferred",
    "win2h",
    "win8h"
   ],
   "labels": {
    "standard": {
     "name": "빠르게",
     "say": "보통 값이에요. 대개 몇 초에서 1분 안에 와요."
    },
    "flex": {
     "name": "플렉스",
     "say": "반값이에요. 대개 1분에서 15분, 붐비면 더 걸리거나 거절될 수 있어요."
    },
    "deferred": {
     "name": "디퍼드",
     "say": "반값이에요. 24시간 안에 와요. 구글 클라우드가 연결된 곳에서만 돼요."
    },
    "win2h": {
     "name": "2시간 안",
     "say": "30% 싸요. 2시간 안에 오는 것이 목표예요. 글이 한 번에 나타나요."
    },
    "win8h": {
     "name": "8시간 안",
     "say": "40% 싸요. 8시간 안에 오는 것이 목표예요. 글이 한 번에 나타나요."
    },
    "batch": {
     "name": "맡겨 두기",
     "say": "반값이에요. 몇 분 만에 올 때가 많지만 늦으면 24시간까지 걸려요. 글이 한 번에 나타나요."
    }
   },
   "why": {
    "model": "이 모델은 이 방법을 지원하지 않아요.",
    "relay": "중계 서버라서 반값으로 처리되는지 확인할 수 없어요.",
    "login": "구글 클라우드 연결이 필요해요."
   },
   "jobs": {
    "main": "flex",
    "translate": "standard",
    "summary": "standard",
    "status": "standard",
    "memory": "standard",
    "assistant": "standard",
    "realtime": "standard",
    "bulk": "batch"
   },
   "modes": {
    "cheap": {},
    "fast": {
     "main": "standard"
    }
   },
   "wait": {
    "main": {
     "then": [
      "batch"
     ],
     "rest": [
      10,
      20,
      40,
      60,
      120
     ],
     "oneTryMin": 15,
     "totalMin": 30,
     "totalChoices": [
      5,
      15,
      30,
      60,
      180
     ],
     "over": "standard"
    },
    "bulk": {
     "rest": [
      60,
      120,
      300,
      600
     ],
     "oneTryMin": 15,
     "totalMin": 1440,
     "over": "keep"
    }
   },
   "overChoices": [
    "standard",
    "keep",
    "ask"
   ]
  },
  "models": {
   "gpt-6.3-astra": {
    "on": {
     "openai": [
      "batch",
      "win2h",
      "win8h"
     ]
    }
   },
   "gpt-6.2-astra": {
    "on": {
     "openai": [
      "batch",
      "win2h",
      "win8h"
     ]
    }
   },
   "gpt-6.2-sol": {
    "on": {
     "openai": [
      "batch",
      "win2h",
      "win8h"
     ]
    }
   },
   "gpt-6.1-terra": {
    "on": {
     "openai": [
      "flex",
      "batch",
      "win2h",
      "win8h"
     ]
    }
   },
   "gpt-6.1-sol": {
    "on": {
     "openai": [
      "flex",
      "batch"
     ]
    }
   },
   "gpt-6-astra": {
    "on": {
     "openai": [
      "flex",
      "batch"
     ]
    }
   },
   "gpt-6-sol": {
    "on": {
     "openai": [
      "flex",
      "batch"
     ]
    }
   },
   "gpt-6-luna": {
    "on": {
     "openai": [
      "flex",
      "batch",
      "win2h",
      "win8h"
     ]
    }
   },
   "gpt-5.6-sol": {
    "on": {
     "openai": [
      "flex",
      "batch"
     ]
    }
   },
   "gpt-5.6-terra": {
    "on": {
     "openai": [
      "flex",
      "batch"
     ]
    }
   },
   "gpt-5.6-luna": {
    "on": {
     "openai": [
      "flex",
      "batch"
     ]
    }
   },
   "gpt-5.5": {
    "on": {
     "openai": [
      "flex",
      "batch"
     ]
    }
   },
   "gpt-5.5-pro": {
    "on": {
     "openai": [
      "flex",
      "batch"
     ]
    }
   },
   "gpt-5.4": {
    "on": {
     "openai": [
      "flex",
      "batch"
     ]
    },
    "rates": {
     "flex": {
      "cacheRead": 0.13
     },
     "batch": {
      "cacheRead": 0.13
     }
    }
   },
   "gpt-5.4-pro": {
    "on": {
     "openai": [
      "flex",
      "batch"
     ]
    }
   },
   "gpt-5.4-mini": {
    "on": {
     "openai": [
      "flex",
      "batch"
     ]
    }
   },
   "gpt-5.4-nano": {
    "on": {
     "openai": [
      "flex",
      "batch"
     ]
    }
   },
   "gpt-4o-mini": {
    "on": {
     "openai": [
      "batch"
     ]
    }
   },
   "gpt-4.1-mini": {
    "on": {
     "openai": [
      "batch"
     ]
    }
   },
   "gpt-5.2": {
    "on": {
     "openai": [
      "flex",
      "batch"
     ]
    }
   },
   "gpt-5.2-pro": {
    "on": {
     "openai": [
      "batch"
     ]
    }
   },
   "gpt-5.1": {
    "on": {
     "openai": [
      "flex",
      "batch"
     ]
    }
   },
   "gpt-4.1": {
    "on": {
     "openai": [
      "batch"
     ]
    }
   },
   "gpt-4o": {
    "on": {
     "openai": [
      "batch"
     ]
    }
   },
   "gemini-4-carbon": {
    "on": {
     "gemini": [
      "flex",
      "batch"
     ],
     "vertex": [
      "deferred"
     ]
    }
   },
   "gemini-4-neon": {
    "on": {
     "gemini": [
      "flex",
      "batch"
     ],
     "vertex": [
      "deferred"
     ]
    }
   },
   "gemini-4-hydrogen": {
    "on": {
     "gemini": [
      "flex",
      "batch"
     ]
    }
   },
   "gemini-helium": {
    "on": {
     "gemini": [
      "flex",
      "batch"
     ],
     "vertex": [
      "deferred"
     ]
    }
   },
   "gemini-3.8-flash": {
    "on": {
     "gemini": [
      "flex",
      "batch"
     ],
     "vertex": [
      "flex",
      "deferred"
     ]
    }
   },
   "gemini-3.6-flash": {
    "on": {
     "gemini": [
      "flex",
      "batch"
     ],
     "vertex": [
      "flex",
      "deferred"
     ]
    }
   },
   "gemini-3.5-flash-lite": {
    "on": {
     "gemini": [
      "flex",
      "batch"
     ],
     "vertex": [
      "flex",
      "deferred"
     ]
    },
    "rates": {
     "flex": {
      "cacheRead": 0.02
     }
    }
   },
   "gemini-3.1-pro-preview": {
    "on": {
     "gemini": [
      "flex",
      "batch"
     ],
     "vertex": [
      "flex",
      "deferred"
     ]
    },
    "rates": {
     "flex": {
      "cacheRead": 0.2
     },
     "batch": {
      "cacheRead": 0.2
     }
    }
   },
   "gemini-3.1-flash-lite": {
    "on": {
     "gemini": [
      "flex",
      "batch"
     ],
     "vertex": [
      "flex",
      "deferred"
     ]
    }
   },
   "gemini-3-flash-preview": {
    "on": {
     "gemini": [
      "flex",
      "batch"
     ],
     "vertex": [
      "flex"
     ]
    },
    "rates": {
     "flex": {
      "cacheRead": 0.05
     },
     "batch": {
      "cacheRead": 0.05
     }
    }
   },
   "gemini-2.5-flash-lite": {
    "on": {
     "gemini": [
      "flex",
      "batch"
     ]
    },
    "rates": {
     "flex": {
      "cacheRead": 0.01
     },
     "batch": {
      "cacheRead": 0.01
     }
    }
   },
   "claude-fable-5-2": {
    "on": {
     "claude": [
      "batch"
     ]
    }
   },
   "claude-mythos-5-2": {
    "on": {
     "claude": [
      "batch"
     ]
    }
   },
   "claude-fable-5-1": {
    "on": {
     "claude": [
      "batch"
     ]
    }
   },
   "claude-mythos-5-1": {
    "on": {
     "claude": [
      "batch"
     ]
    }
   },
   "claude-fable-5": {
    "on": {
     "claude": [
      "batch"
     ]
    }
   },
   "claude-mythos-5": {
    "on": {
     "claude": [
      "batch"
     ]
    }
   },
   "claude-opus-5-6": {
    "on": {
     "claude": [
      "batch"
     ]
    }
   },
   "claude-opus-5-5": {
    "on": {
     "claude": [
      "batch"
     ]
    }
   },
   "claude-opus-5": {
    "on": {
     "claude": [
      "batch"
     ]
    }
   },
   "claude-opus-4-8": {
    "on": {
     "claude": [
      "batch"
     ]
    }
   },
   "claude-opus-4-7": {
    "on": {
     "claude": [
      "batch"
     ]
    }
   },
   "claude-opus-4-6": {
    "on": {
     "claude": [
      "batch"
     ]
    }
   },
   "claude-opus-4-5": {
    "on": {
     "claude": [
      "batch"
     ]
    }
   },
   "claude-sonnet-5-6": {
    "on": {
     "claude": [
      "batch"
     ]
    }
   },
   "claude-sonnet-5-5": {
    "on": {
     "claude": [
      "batch"
     ]
    }
   },
   "claude-sonnet-5": {
    "on": {
     "claude": [
      "batch"
     ]
    }
   },
   "claude-sonnet-4-6": {
    "on": {
     "claude": [
      "batch"
     ]
    }
   },
   "claude-haiku-5-5": {
    "on": {
     "claude": [
      "batch"
     ]
    }
   },
   "claude-haiku-4-5": {
    "on": {
     "claude": [
      "batch"
     ]
    }
   }
  }
 }
}''')
import re as _rw


def _way_row(model_id):
    name = _rw.sub(r"^models/", "", str(model_id or "").strip())
    name = _rw.sub(r"^(?:openai|google|vertex|anthropic)/", "", name)
    if name.startswith("claude-"):
        name = _rw.sub(r"([0-9])[.]([0-9])", "\\1-\\2", name)
    short = _rw.sub(r"-(?:[0-9]{8}|[0-9]{4}-[0-9]{2}-[0-9]{2})$", "", name)
    rows = SHARED["ways"]["models"]
    return rows.get(name) or rows.get(short)


def ways_of(conn, model_id):
    """이 연결(openai · gemini · vertex · claude)에서 이 모델에 되는 싼 길 이름들. 모르는 모델 · 중계 서버는 빈 목록"""
    return ((_way_row(model_id) or {}).get("on") or {}).get(conn, [])


def way_info(conn, model_id, way):
    """길 하나의 켜는 칸 · 확인하는 칸(안 되면 None · 'standard' 는 보통 값)"""
    if way == "standard" or way in ways_of(conn, model_id):
        return (SHARED["ways"]["table"].get(conn) or {}).get(way)
    return None


def way_rates(rates, conn, model_id, way):
    """표준 단가 {input, cacheRead, ...} 를 실제로 처리된 길의 단가로 바꿔요"""
    info = {"x": 1} if way == "standard" else way_info(conn, model_id, way)
    if not info:
        return None
    out = {k: float(f"{v * info['x']:.12g}") for k, v in rates.items() if isinstance(v, (int, float))}
    out.update(((_way_row(model_id) or {}).get("rates") or {}).get(way) or {})
    return out
