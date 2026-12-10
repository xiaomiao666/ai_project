/// <reference types="vite/client" />

declare module 'mammoth/mammoth.browser' {
  interface RawTextResult {
    value: string
  }

  const mammoth: {
    extractRawText(input: { arrayBuffer: ArrayBuffer }): Promise<RawTextResult>
  }

  export default mammoth
}
