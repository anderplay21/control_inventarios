/**
 * ERP · Gastos · Compras a no obligados a facturar, con resolución DIAN y CUDS.
 * La pantalla está en pages/erp/compras.tsx; esta solo fija el tipo.
 */
import React, { useState } from 'react'
import { Box, Button, Typography } from '@mui/material'
import { Add, Description } from '@mui/icons-material'
import { useSearchParams } from 'react-router-dom'
import { Layout } from '@/components/layout/Layout'
import { ERP_COLOR, FormularioCompra, ListadoCompras, usePermisos } from '@/pages/erp/compras'
import { VAR } from '@/config/marca'

export default function ERPDocumentoSoporte() {
  const permisos = usePermisos()
  const [nuevo, setNuevo] = useState(false)
  const [params, setParams] = useSearchParams()
  return (
    <Layout title="ERP — Documento soporte">
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 3 }}>
        <Box sx={{ width: 36, height: 36, borderRadius: '10px', display: 'flex', alignItems: 'center', justifyContent: 'center',
          background: `linear-gradient(135deg, ${ERP_COLOR} 0%, #0D2347 100%)` }}>
          <Description sx={{ color: '#fff', fontSize: 18 }} />
        </Box>
        <Box>
          <Typography variant="h6" sx={{ fontWeight: 700, lineHeight: 1.2 }}>Documento soporte</Typography>
          <Typography variant="body2" sx={{ color: VAR.textoSecundario, fontSize: 12 }}>ERP · Gastos · Compras a no obligados a facturar, con resolución DIAN y CUDS</Typography>
        </Box>
      </Box>
      <ListadoCompras tipo="DOCUMENTO_SOPORTE" onNuevo={permisos.registrar && (
        <Button variant="contained" startIcon={<Add />} onClick={() => setNuevo(true)} sx={{ bgcolor: ERP_COLOR, '&:hover': { bgcolor: '#0D2347' } }}>
          Nuevo documento soporte
        </Button>
      )} />
      {nuevo && <FormularioCompra tipo="DOCUMENTO_SOPORTE" onClose={() => setNuevo(false)} onGuardado={id => {
        setNuevo(false); const p = new URLSearchParams(params); p.set('doc', String(id)); setParams(p, { replace: true })
      }} />}
    </Layout>
  )
}
