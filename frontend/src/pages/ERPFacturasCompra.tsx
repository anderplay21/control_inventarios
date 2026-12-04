/**
 * ERP · Gastos · Facturas de proveedor con líneas, notas y retenciones.
 * La pantalla está en pages/erp/compras.tsx; esta solo fija el tipo.
 */
import React, { useState } from 'react'
import { Box, Button, Typography } from '@mui/material'
import { Add, ReceiptLong, UploadFile } from '@mui/icons-material'
import { useSearchParams } from 'react-router-dom'
import { Layout } from '@/components/layout/Layout'
import { ERP_COLOR, FormularioCompra, ImportarXML, ListadoCompras, usePermisos } from '@/pages/erp/compras'
import { VAR } from '@/config/marca'

export default function ERPFacturasCompra() {
  const permisos = usePermisos()
  const [nuevo, setNuevo] = useState(false)
  const [xml, setXml] = useState(false)
  const [params, setParams] = useSearchParams()
  return (
    <Layout title="ERP — Facturas de compra">
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 3 }}>
        <Box sx={{ width: 36, height: 36, borderRadius: '10px', display: 'flex', alignItems: 'center', justifyContent: 'center',
          background: `linear-gradient(135deg, ${ERP_COLOR} 0%, #0D2347 100%)` }}>
          <ReceiptLong sx={{ color: '#fff', fontSize: 18 }} />
        </Box>
        <Box>
          <Typography variant="h6" sx={{ fontWeight: 700, lineHeight: 1.2 }}>Facturas de compra</Typography>
          <Typography variant="body2" sx={{ color: VAR.textoSecundario, fontSize: 12 }}>ERP · Gastos · Facturas de proveedor con líneas, notas y retenciones</Typography>
        </Box>
      </Box>
      <ListadoCompras tipo="FACTURA" onNuevo={permisos.registrar && (
        <Box sx={{ display: 'flex', gap: 1 }}>
          <Button variant="outlined" startIcon={<UploadFile />} onClick={() => setXml(true)} data-prueba="importar-xml">Importar XML</Button>
          <Button variant="contained" startIcon={<Add />} onClick={() => setNuevo(true)} sx={{ bgcolor: ERP_COLOR, '&:hover': { bgcolor: '#0D2347' } }}>
            Nueva factura
          </Button>
        </Box>
      )} />
      {xml && <ImportarXML onClose={() => setXml(false)} onGuardado={id => {
        setXml(false); const p = new URLSearchParams(params); p.set('doc', String(id)); setParams(p, { replace: true })
      }} />}
      {nuevo && <FormularioCompra tipo="FACTURA" onClose={() => setNuevo(false)} onGuardado={id => {
        setNuevo(false); const p = new URLSearchParams(params); p.set('doc', String(id)); setParams(p, { replace: true })
      }} />}
    </Layout>
  )
}
