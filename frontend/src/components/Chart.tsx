import { useEffect, useRef } from 'react'
import * as echarts from 'echarts'

/** 极简 echarts 封装：只做 init / setOption / resize / dispose，不引第三方包装库。 */
export default function Chart({ option, height = 300 }: { option: any; height?: number }) {
  const boxRef = useRef<HTMLDivElement>(null)
  const instRef = useRef<echarts.ECharts | null>(null)

  useEffect(() => {
    if (!boxRef.current) return
    const inst = echarts.init(boxRef.current)
    instRef.current = inst
    const onResize = () => inst.resize()
    window.addEventListener('resize', onResize)
    return () => {
      window.removeEventListener('resize', onResize)
      inst.dispose()
      instRef.current = null
    }
  }, [])

  useEffect(() => {
    instRef.current?.setOption(option, true)
  }, [option])

  return <div ref={boxRef} style={{ width: '100%', height }} />
}
