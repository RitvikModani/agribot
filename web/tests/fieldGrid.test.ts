import { readFileSync, readdirSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { decodeAgbm, type AgbmMap } from '../src/lib/agbm'
import {
  HEAT_STOPS,
  applyResolution,
  cellCode,
  cellHistory,
  compareSeasons,
  cropName,
  diseaseName,
  heatColor,
  heatGrid,
  heatValue,
  hotspots,
  northAngle,
  placeOf,
  sampleHeat,
  scaleBarM,
  spread,
  toLatLng,
  topDiseases,
  trendRows,
} from '../src/lib/fieldGrid'

const fixture = (name: string) => readFileSync(new URL(`./fixtures/${name}`, import.meta.url))
const sample = () => decodeAgbm(fixture('agbm-sample.agbm.gz'))

const DEMO = new URL('../public/fieldmaps/', import.meta.url)
interface DemoIndex {
  seasons: { id: string; crop: string; endedAt: string | null }[]
  sessions: { id: string; seasonId: string; seq: number; mapPath: string }[]
}
const demoIndex = JSON.parse(readFileSync(new URL('index.json', DEMO), 'utf8')) as DemoIndex
const demoSeason = async (i: number): Promise<AgbmMap[]> =>
  Promise.all(
    demoIndex.sessions.filter((s) => s.seasonId === demoIndex.seasons[i].id).map((s) => decodeAgbm(readFileSync(new URL(s.mapPath, DEMO)))),
  )

describe('cell codes and names match the server', () => {
  it('names cells like api/app/fieldmap/grid.py cell_code', () => {
    expect(cellCode(0, 0)).toBe('A1')
    expect(cellCode(1, 2)).toBe('B3')
    expect(cellCode(25, 9)).toBe('Z10')
    expect(cellCode(26, 0)).toBe('AA1')
    expect(cellCode(701, 0)).toBe('ZZ1')
    expect(cellCode(702, 4)).toBe('AAA5')
  })

  it('shows PlantVillage labels the way plantvillage.display does', () => {
    expect(diseaseName('Tomato___Late_blight')).toBe('Late blight')
    expect(diseaseName('Tomato___Tomato_Yellow_Leaf_Curl_Virus')).toBe('Yellow leaf curl virus')
    expect(diseaseName('Tomato___Tomato_mosaic_virus')).toBe('Mosaic virus')
    expect(diseaseName('Tomato___Spider_mites Two-spotted_spider_mite')).toBe('Spider mites (two-spotted)')
    expect(diseaseName('Potato___Early_blight')).toBe('Early blight')
    expect(cropName('Pepper,_bell')).toBe('Bell pepper')
    expect(cropName('Tomato')).toBe('Tomato')
  })

  it('names the all-India crops the way plantvillage.crop_display does', () => {
    expect(cropName('Rice')).toBe('Rice (paddy)')
    expect(cropName('Pigeon_pea')).toBe('Pigeon pea (red gram)')
    expect(cropName('Black_gram')).toBe('Black gram')
    expect(cropName('Snake_gourd')).toBe('Snake gourd')
    expect(cropName('Cabbage_cauliflower')).toBe('Cabbage or cauliflower')
    expect(diseaseName('Rice___Tungro_(virus)')).toBe('Tungro (virus)')
  })

  it('the demo field folder holds only the index and map files', () => {
    const files = readdirSync(DEMO).sort()
    expect(files).toEqual(['index.json', ...demoIndex.sessions.map((s) => s.mapPath)].sort())
  })
})

describe('heat: share of a cell’s decided frames that found disease', () => {
  it('is null where there is nothing to say, the share otherwise, and a person’s verdict when resolved', async () => {
    const m = await sample()
    const v = (r: number, c: number) => heatValue(m.cells[r * m.cols + c])
    expect(v(0, 0)).toBe(0) // healthy 4 of 4
    expect(v(0, 1)).toBeCloseTo(0.8) // 4 diseased of 5
    expect(v(0, 2)).toBeCloseTo(1 / 3)
    expect(v(0, 3)).toBeNull() // unscanned
    expect(v(1, 0)).toBeNull() // unsure: the pin says it, not the colour
    expect(v(2, 1)).toBeNull() // unsure with one diseased frame: still not enough to colour
    expect(v(1, 2)).toBe(1) // resolved diseased
    expect(v(1, 3)).toBe(0) // healthy, a saturated count
  })

  it('interpolates smoothly between cell centres, ignoring cells with no value', () => {
    const g = { rows: 1, cols: 3, cellM: 2, values: [0, 1, null], scanned: [true, true, true] }
    expect(sampleHeat(g, 1, 1)).toEqual({ value: 0, scanned: true }) // centre of the first cell
    expect(sampleHeat(g, 2, 1).value).toBeCloseTo(0.5) // halfway between the first two centres
    expect(sampleHeat(g, 2.5, 1).value).toBeCloseTo(0.75)
    expect(sampleHeat(g, 0, 1).value).toBe(0) // the field edge takes the edge cell's value
    expect(sampleHeat(g, 4.5, 1).value).toBe(1) // between a value and an empty cell: only the value counts
    expect(sampleHeat({ ...g, values: [null, null, null] }, 3, 1).value).toBeNull()
  })

  it('fills a scanned cell with no value from its neighbours, never an unscanned one', async () => {
    const m = await sample()
    const g = heatGrid(m)
    expect(g.values[1 * m.cols + 0]).toBeCloseTo((0 + 0.8 + 1) / 3) // B1 is unsure: A1, A2, B2 have values
    expect(g.values[0 * m.cols + 3]).toBeNull() // A4 unscanned stays empty
    expect(g.values[0]).toBe(0)
  })

  it('says which points are on unscanned ground', async () => {
    const g = heatGrid(await sample())
    expect(sampleHeat(g, 7, 1).scanned).toBe(false) // A4 is unscanned
    expect(sampleHeat(g, 7.99, 1.5).scanned).toBe(false)
    expect(sampleHeat(g, 1, 1).scanned).toBe(true)
    expect(sampleHeat(g, 8, 6).scanned).toBe(false) // the far corner (C4) is still on the field
  })

  it('runs green, through yellow-orange, to red', () => {
    expect(heatColor(0)).toEqual(HEAT_STOPS[0].rgb)
    expect(heatColor(0.5)).toEqual(HEAT_STOPS[1].rgb)
    expect(heatColor(1)).toEqual(HEAT_STOPS[2].rgb)
    expect(heatColor(-1)).toEqual(heatColor(0))
    expect(heatColor(7)).toEqual(heatColor(1))
    const luma = ([r, g, b]: number[]) => 0.2126 * r + 0.7152 * g + 0.0722 * b
    const steps = [0, 0.25, 0.5, 0.75, 1].map((v) => luma(heatColor(v)))
    for (let i = 1; i < steps.length; i++) expect(steps[i]).toBeLessThan(steps[i - 1]) // darker as it gets worse
  })
})

describe('a person resolves a pin', () => {
  it('as diseased: the cell, its pin and this scan’s trend point follow', async () => {
    const m = await sample()
    const out = applyResolution(m, { row: 2, col: 1, status: 'diseased', label: 'Tomato___Septoria_leaf_spot', at: 1765100000 })
    const cell = out.cells[2 * m.cols + 1]
    expect(cell).toMatchObject({ status: 'diseased', dominant: 'Tomato___Septoria_leaf_spot', reason: null, resolved: true })
    expect(out.pins.find((p) => p.row === 2 && p.col === 1)).toMatchObject({
      resolution: 'diseased',
      resolvedLabel: 'Tomato___Septoria_leaf_spot',
      resolvedAt: 1765100000,
    })
    const last = out.trend[out.trend.length - 1]
    expect(last.diseased).toBe(4)
    expect(last.affected[m.diseases.indexOf('Tomato___Septoria_leaf_spot')]).toBe(1)
    expect(out.trend[0]).toEqual(m.trend[0]) // earlier scans keep their numbers
    expect(m.cells[2 * m.cols + 1].status).toBe('unsure') // the original is untouched
  })

  it('as healthy: no disease named', async () => {
    const m = await sample()
    const out = applyResolution(m, { row: 1, col: 0, status: 'healthy', label: null, at: 1765100000 })
    expect(out.cells[1 * m.cols]).toMatchObject({ status: 'healthy', dominant: null, resolved: true })
    expect(out.pins[0]).toMatchObject({ resolution: 'healthy', resolvedLabel: null })
    expect(out.trend[out.trend.length - 1].scanned).toBe(9)
  })

  it('only to one of this crop’s diseases, and only where there is a pin', async () => {
    const m = await sample()
    expect(() => applyResolution(m, { row: 2, col: 1, status: 'diseased', label: 'Potato___Late_blight', at: 1 })).toThrow(/tomato diseases/i)
    expect(() => applyResolution(m, { row: 2, col: 1, status: 'diseased', label: null, at: 1 })).toThrow(/tomato diseases/i)
    expect(() => applyResolution(m, { row: 0, col: 0, status: 'healthy', label: null, at: 1 })).toThrow(/no unsure pin/i)
  })
})

describe('trends stay inside one crop', () => {
  it('turns the trend into shares of the scanned grids and of the diseased ones', async () => {
    const m = await sample()
    const rows = trendRows(m)
    expect(rows).toHaveLength(2)
    expect(rows[1]).toMatchObject({ at: 1765000000, scanned: 9, diseased: 3 })
    expect(rows[1].pct).toBeCloseTo(3 / 9)
    expect(rows[1].byDisease[2]).toBeCloseTo(3 / 9) // late blight
    expect(rows[1].share[2]).toBe(1) // all of the diseased cells
    expect(rows[0].share.every((s, i) => (i === 2 ? s === 1 : s === 0))).toBe(true)
  })

  it('keeps the four biggest diseases and folds the rest into Other', async () => {
    const season = await demoSeason(2)
    const last = season[season.length - 1]
    const { top, other } = topDiseases(last)
    expect(top.length).toBeLessThanOrEqual(4)
    expect(last.diseases[top[0]]).toBe('Tomato___Late_blight')
    expect(new Set([...top, ...other]).size).toBe(top.length + other.length)
    for (const i of [...top, ...other]) expect(last.trend.some((t) => t.affected[i] > 0)).toBe(true)
  })

  it('measures spread between the last two scans', async () => {
    const season = await demoSeason(2)
    const last = season[season.length - 1]
    const s = spread(last)!
    expect(s.days).toBeCloseTo(7, 0)
    const blight = s.diseases.find((d) => d.label === 'Tomato___Late_blight')!
    expect(blight.deltaCells).toBe(last.trend[5].affected[blight.index] - last.trend[4].affected[blight.index])
    expect(blight.deltaCells).toBeGreaterThan(0)
    expect(blight.ptsPerWeek).toBeCloseTo(blight.deltaPts * (7 / s.days))
    expect(spread({ ...last, trend: last.trend.slice(0, 1) })).toBeNull()
  })

  it('finds the cells that keep coming back diseased', async () => {
    const season = await demoSeason(2)
    const spots = hotspots(season, 5)
    expect(spots).toHaveLength(5)
    expect(spots[0].diseasedScans).toBeGreaterThanOrEqual(spots[4].diseasedScans)
    expect(spots[0].diseasedScans).toBeGreaterThan(1)
    const h = cellHistory(season, spots[0].row, spots[0].col)
    expect(h).toHaveLength(season.length)
    expect(h.filter((x) => x.status === 'diseased')).toHaveLength(spots[0].diseasedScans)
    expect(spots[0].code).toBe(cellCode(spots[0].row, spots[0].col))
  })

  it('refuses to mix seasons or crops', async () => {
    const [potato, tomatoOld, tomato] = await Promise.all([demoSeason(0), demoSeason(1), demoSeason(2)])
    expect(() => hotspots([...tomato, ...tomatoOld])).toThrow(/one season/)
    expect(() => compareSeasons(tomato[tomato.length - 1], potato[potato.length - 1])).toThrow(/same crop/)
    const both = compareSeasons(tomato[tomato.length - 1], tomatoOld[tomatoOld.length - 1])
    expect(both.map((p) => p.scan)).toEqual([1, 2, 3, 4, 5, 6])
    expect(both[5].other).toBeNull() // the old season had four scans
    expect(both[0].other).toBeCloseTo(tomatoOld[3].trend[0].diseased / tomatoOld[3].trend[0].scanned)
  })
})

describe('map furniture', () => {
  it('picks a round scale bar about a quarter of the field', () => {
    expect(scaleBarM(40)).toBe(10)
    expect(scaleBarM(8)).toBe(2)
    expect(scaleBarM(300)).toBe(50)
    expect(scaleBarM(2)).toBe(0.5)
  })

  it('points north from the rows’ compass bearing (rows run left to right)', () => {
    expect(northAngle(0)).toBe(90) // rows run north: north is to the right
    expect(northAngle(90)).toBe(0) // rows run east: north is up
    expect(northAngle(32)).toBe(58)
    expect(northAngle(180)).toBe(270)
  })

  it('turns field metres into lat/lng the way grid.py does', async () => {
    const season = await demoSeason(2)
    const m = season[season.length - 1]
    for (const p of m.pins) {
      const [lat, lng] = toLatLng(m, p.x, p.y)!
      expect(lat).toBeCloseTo(p.lat!, 7)
      expect(lng).toBeCloseTo(p.lng!, 7)
    }
    expect(toLatLng({ ...m, originLat: null, originLng: null }, 1, 1)).toBeNull()
  })

  it('places a pin by GPS when the field has an anchor, by field metres otherwise', () => {
    expect(placeOf({ lat: 17.98012, lng: 79.53041, x: 3, y: 4 })).toBe('17.98012° N, 79.53041° E')
    expect(placeOf({ lat: -1.5, lng: -70.25, x: 3, y: 4 })).toBe('1.50000° S, 70.25000° W')
    expect(placeOf({ lat: null, lng: null, x: 12.34, y: 4 })).toBe('12.3 m along, 4.0 m across')
  })
})
