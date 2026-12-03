# Full Spectrum 0.9.6: cómo guarda las mezclas

Las definiciones de mezclas de FullSpectrum se guardan por separado de la malla.

## Qué mirar al abrir el 3MF como ZIP

1. **`Metadata/project_settings.config`** es JSON. `filament_colour` contiene
   solo los colores físicos, en el orden de sus posiciones. No hay que
   añadir un color virtual a esa lista.
2. En ese mismo JSON, **`mixed_filament_definitions`** es una cadena de
   recetas separadas por punto y coma. En esta versión una fila incluye
   componentes físicos (numerados desde 1), si está activa, si es personalizada,
   el porcentaje del segundo componente, modo de distribución, estado de
   borrado y un identificador estable. Las filas con tres componentes
   especifican los índices en `g…` y sus pesos en `w…`.
3. **`3D/Objects/*.model`** contiene el XML de la malla. Cada atributo
   **`paint_color`** apunta al número del filamento. Primero se numeran
   los físicos; luego las recetas activas no borradas en el orden en que
   aparecen. Los IDs estables de receta (`u…`) no son IDs de pintura.
   Los 3MF pintados a mano pueden tener un árbol de pintura dentro de una
   sola cara. Modeltri subdivide la geometría y escribe un único estado
   por triángulo, sin necesidad de guardar ese árbol.

Por ejemplo, con cuatro bobinas, los IDs 1–4 se escriben como
`4`, `8`, `0C`, `1C`. Si se activa una primera mezcla, su ID 5 se
escribe como `2C`. Una fila sencilla de mezcla al 50 % para las bobinas
1 y 2 tiene la forma:

```text
1,2,1,1,50,0,g,w,m2,z0,xa0,xb0,d0,o0,u10001
```

A partir del estado 18 hay más de un dígito antes de `C`: la versión
0.9.6 repite un dígito de continuación por cada tramo de 15. Por ejemplo,
los IDs 17, 18, 32 y 33 son `EC`, `0FC`, `EFC` y `0FFC`.
No es intercambiable con el codificador de Orca estándar para índices altos.

## Usarlo en Modeltri

```powershell
py -m modeltri entrada.glb salida.3mf --format full-spectrum --size-mm 65 --palette "#808080,#6B4F2A,#F2D2B7,#FFFFFF" --mix-ratios 25,50,75 --triple-mixes
```

- `--palette` indica las 2–4 bobinas físicas, en el orden de Full Spectrum.
  `--mix-ratios` ofrece porcentajes del segundo filamento de cada pareja;
  `--triple-mixes` añade cuatro proporciones predefinidas por terna.
- `--colors` puede limitar los estados totales (físicos más virtuales);
  al menos debe incluir todos los físicos. No se exportan mezclas que no
  se hayan usado. Se comprueba cada receta antes de asignarla a la malla.
- Los RGB virtuales para la aproximación usan el mismo modelo polinómico
  FilamentMixer del código de Full Spectrum 0.9.6. Es una **estimación de
  la apariencia**, no una medición de lo que imprimirán tus bobinas.
- En Full Spectrum, abre el resultado **como proyecto**, selecciona tu
  perfil de impresora y de materiales correcto y revisa la vista previa.
  El paquete no contiene G-code ni perfiles de entrega a la máquina.

### Compatibilidad

La referencia es la [versión 0.9.6](https://github.com/ratdoux/OrcaSlicer-FullSpectrum/releases/tag/v0.9.6),
cuyo código está en el mismo commit que la copia de Windows inspeccionada.
Las [notas de Full Spectrum](https://github.com/ratdoux/OrcaSlicer-FullSpectrum/releases)
documentan cambios posteriores en el guardado de mezclas, incluida una
representación nueva y mantenimiento de un formato heredado. No se da
por supuesta la compatibilidad con las versiones posteriores.

Modelo de predicción: [FilamentMixer](https://github.com/justinh-rahb/filament-mixer),
de Justin Hayes (MIT). Los coeficientes del commit 40f6e023 se distribuyen
con su aviso de licencia en `src/modeltri/data/`.
