import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  readParcel, hasSelectionKey, coordinateInKarnataka, localTileUrl,
} from '../src/components/internal/gis/cadastralData.ts'

test('source survey, Hissa and composite label are kept separate', () => {
  const record = readParcel({
    Surveynumber_Old: ' 1 A', HissaNo: '*', Label: '*_1A', Category: 'Parcel',
    KGISVillageCode: '0101010001', LGD_VillageCode: 0,
  })
  assert.equal(record.survey, '1 A')
  assert.equal(record.hissa, '*')
  assert.equal(record.label, '*_1A')
  assert.equal(record.villageCode, '0101010001')
  assert.equal(record.lgdCode, '')
  assert.equal(hasSelectionKey(record), false)
})

test('selection key is reference-only and requires valid parcel and identifiers', () => {
  const props = { OBJECTID: 8, KGISCadastralID: 10, KGISVillageCode: '001', Category: 'Parcel' }
  assert.equal(hasSelectionKey(readParcel(props)), true)
  assert.equal(hasSelectionKey(readParcel({ ...props, Category: 'Road' })), false)
  assert.equal(hasSelectionKey(readParcel({ ...props, KGISCadastralID: 0 })), false)
  assert.equal(hasSelectionKey(readParcel({ ...props, OBJECTID: '8' })), false)
  assert.equal(hasSelectionKey(readParcel({ ...props, KGISVillageCode: '' })), false)
})

test('coordinate jump respects source metadata extent', () => {
  assert.deepEqual(coordinateInKarnataka('13', '77'), [77, 13])
  for (const args of [['', '77'], ['0', '77'], ['NaN', '77'], ['13', '80']]) {
    assert.equal(coordinateInKarnataka(...args), null)
  }
})

test('tile URL is local-development only', () => {
  assert.equal(localTileUrl(true, 'localhost'), 'http://127.0.0.1:8787/karnataka.pmtiles')
  assert.equal(localTileUrl(true, '127.0.0.1'), 'http://127.0.0.1:8787/karnataka.pmtiles')
  assert.equal(localTileUrl(false, 'localhost'), null)
  assert.equal(localTileUrl(true, 'example.org'), null)
})
