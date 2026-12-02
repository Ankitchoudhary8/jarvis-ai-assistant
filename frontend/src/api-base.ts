export const API = window.location.port === '8000' ? window.location.origin : 'http://127.0.0.1:8000'
export const AMBIENT_WS = API.replace(/^http/, 'ws') + '/ambient/ws'
