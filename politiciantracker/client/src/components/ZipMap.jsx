import { GeoJSON, MapContainer, TileLayer } from 'react-leaflet'

const AUSTIN = [30.29, -97.74]

const baseStyle = { color: '#3b4a63', weight: 1, fillColor: '#60a5fa', fillOpacity: 0.15 }
const selectedStyle = { color: '#ef5a4c', weight: 3, fillColor: '#ef5a4c', fillOpacity: 0.35 }
const hoverStyle = { fillOpacity: 0.3 }

export default function ZipMap({ zips, selectedZip, onSelect }) {
  const style = (feature) =>
    feature.properties.zip === selectedZip ? selectedStyle : baseStyle

  const onEachFeature = (feature, layer) => {
    const { zip, city } = feature.properties
    layer.bindTooltip(`${zip} · ${city}`, { sticky: true })
    layer.on({
      click: () => onSelect(zip),
      mouseover: () => layer.setStyle(hoverStyle),
      mouseout: () => layer.setStyle(style(feature)),
    })
  }

  return (
    <MapContainer center={AUSTIN} zoom={10} className="map">
      <TileLayer
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
        url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
      />
      {zips && (
        // key forces a re-render so the selected zip gets its highlight
        <GeoJSON key={selectedZip || 'none'} data={zips} style={style} onEachFeature={onEachFeature} />
      )}
    </MapContainer>
  )
}
