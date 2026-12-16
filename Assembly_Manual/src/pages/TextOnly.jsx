import { useEffect, useContext } from 'react';
import { ModelContext } from '/Components/ModelContext';

/**
 * A how-to that has text but no 3D sequence yet.
 *
 * The text comes from public/content/howto.json, keyed by the id this sets as
 * the current path. The invisible mesh is there because the page is rendered
 * inside <Bounds observe>, which needs something to measure.
 *
 * To give one of these a 3D sequence, copy H1.jsx, point useGLTF at the new
 * animated GLB in public/, and route the id to it in HowToSection.jsx.
 */
export default function TextOnly({ id }) {
    let { setClickedPath } = useContext(ModelContext)

    useEffect(() => {
        setClickedPath(id)
    }, [id])

    return <mesh visible={false}>
        <boxGeometry args={[1, 1, 1]} />
        <meshBasicMaterial transparent opacity={0} />
    </mesh>
}
