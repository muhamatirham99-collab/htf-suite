import { NextRequest, NextResponse } from 'next/server';

export const dynamic = 'force-dynamic';

const API_URL = (process.env.HTF_API_URL || 'http://localhost:8000').replace(/\/$/, '');

type RouteContext = { params: { path: string[] } };

async function forward(request: NextRequest, context: RouteContext): Promise<NextResponse> {
  const segments = context.params.path ?? [];
  const target = `${API_URL}/${segments.join('/')}${request.nextUrl.search}`;
  const headers = new Headers();
  const contentType = request.headers.get('content-type');
  if (contentType) {
    headers.set('content-type', contentType);
  }
  const accept = request.headers.get('accept');
  if (accept) {
    headers.set('accept', accept);
  }
  const apiKey = process.env.HTF_API_KEY;
  if (apiKey) {
    headers.set('x-api-key', apiKey);
  }
  try {
    const init: RequestInit = { method: request.method, headers, cache: 'no-store' };
    if (request.method !== 'GET' && request.method !== 'HEAD') {
      init.body = await request.text();
    }
    const upstream = await fetch(target, init);
    const body = await upstream.arrayBuffer();
    const responseHeaders = new Headers();
    responseHeaders.set('content-type', upstream.headers.get('content-type') || 'application/json');
    responseHeaders.set('cache-control', 'no-store');
    return new NextResponse(body, { status: upstream.status, headers: responseHeaders });
  } catch (error) {
    return NextResponse.json(
      { detail: `HTF API unreachable at ${API_URL}: ${String(error)}` },
      { status: 502 },
    );
  }
}

export const GET = forward;
export const POST = forward;
export const PUT = forward;
export const DELETE = forward;
