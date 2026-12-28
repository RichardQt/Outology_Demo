import type {
  ChatRequest,
  ChatResponse,
  HealthResponse,
  OntologyResponse,
  QuestionId,
  QuestionMetaOut,
  QuestionRunResponse,
  RunAllQuestionsResponse,
  SimulateRequest,
  TopologyResponse,
} from '@/types/api'

export class ApiError extends Error {
  status: number
  detail: string

  constructor(status: number, detail: string) {
    super(detail)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
  }
}

async function parseErrorDetail(res: Response): Promise<string> {
  try {
    const body = (await res.json()) as {
      detail?: string | Array<{ msg?: string; loc?: Array<string | number> }>
    }
    if (typeof body.detail === 'string' && body.detail.trim()) {
      return body.detail.trim()
    }
    if (Array.isArray(body.detail) && body.detail.length > 0) {
      return body.detail
        .map((item) => {
          const msg = item.msg?.replace(/^Value error,\s*/i, '') ?? '参数校验失败'
          return msg
        })
        .join('；')
    }
  } catch {
    // 非 JSON 响应回退文本
  }
  return `请求失败（HTTP ${res.status}）`
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    ...init,
    headers: {
      Accept: 'application/json',
      ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
      ...(init?.headers ?? {}),
    },
  })
  if (!res.ok) {
    throw new ApiError(res.status, await parseErrorDetail(res))
  }
  return (await res.json()) as T
}

export function fetchHealth(): Promise<HealthResponse> {
  return requestJson<HealthResponse>('/api/health')
}

export function fetchOntology(): Promise<OntologyResponse> {
  return requestJson<OntologyResponse>('/api/ontology')
}

export function fetchTopology(): Promise<TopologyResponse> {
  return requestJson<TopologyResponse>('/api/topology')
}

export function postSimulate(req: SimulateRequest): Promise<TopologyResponse> {
  return requestJson<TopologyResponse>('/api/simulate', {
    method: 'POST',
    body: JSON.stringify(req),
  })
}

export function fetchQuestions(): Promise<QuestionMetaOut[]> {
  return requestJson<QuestionMetaOut[]>('/api/questions')
}

export function runQuestion(
  questionId: QuestionId,
  includeTopology = true,
): Promise<QuestionRunResponse> {
  return requestJson<QuestionRunResponse>(
    `/api/questions/${questionId}?include_topology=${includeTopology ? 'true' : 'false'}`,
    { method: 'POST' },
  )
}

export function runAllQuestions(includeTopology = false): Promise<RunAllQuestionsResponse> {
  return requestJson<RunAllQuestionsResponse>(
    `/api/questions/run-all?include_topology=${includeTopology ? 'true' : 'false'}`,
    { method: 'POST' },
  )
}

export function postChat(req: ChatRequest): Promise<ChatResponse> {
  return requestJson<ChatResponse>('/api/chat', {
    method: 'POST',
    body: JSON.stringify({
      question: req.question,
      include_topology: req.include_topology ?? true,
    }),
  })
}
