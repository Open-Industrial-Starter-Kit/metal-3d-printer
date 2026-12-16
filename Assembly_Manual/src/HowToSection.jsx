import HowToMenu from './Containers/HowToMenu.jsx'
import { HashRouter as Router, Routes, Route } from "react-router-dom";
import H1 from './pages/H1.jsx';
import H2 from './pages/H2.jsx';
import H4 from './pages/H4.jsx';
import H10 from './pages/H10.jsx';
import TextOnly from './pages/TextOnly.jsx';

import HowToText from './Containers/HowToText.jsx';
import { Canvas } from '@react-three/fiber';
import { OrbitControls, Bounds } from '@react-three/drei';
import { Perf } from 'r3f-perf'

export default function HowToSection() {
    /*     const api = useBounds()
        api.refresh().fit() */


    return <>

        <HowToMenu />
        <section id="HowToArea">
            <div id='HowToImgArea'>
                <Canvas linear flat
                    camera={{
                        fov: 45,
                        near: 0.5,
                        far: 5000,
                        position: [7, 1, 10]
                    }}
                >
                    <color args={['#f5f5f5']} attach="background" />
                    <OrbitControls />
                    <Perf position="bottom-right" />

                    {/* <directionalLight position={[1, 2, 3]} intensity={10} /> */}
                    {/* <ambientLight intensity={10} /> */}
                    <Bounds
                        fit
                        clip
                        observe
                        damping={2}
                        margin={1}
                    >
                        <Routes>
                            {/* With a 3D sequence, from the OLSK laser's manual */}
                            <Route path='/H1' element={<H1 />} />
                            <Route path='/H2' element={<H2 />} />
                            <Route path='/H4' element={<H4 />} />
                            <Route path='/H10' element={<H10 />} />
                            {/* Text only for now - this machine's own techniques */}
                            <Route path='/H20' element={<TextOnly id='H20' />} />
                            <Route path='/H21' element={<TextOnly id='H21' />} />
                            <Route path='/H22' element={<TextOnly id='H22' />} />
                            <Route path='/H23' element={<TextOnly id='H23' />} />

                        </Routes>
                    </Bounds>
                </Canvas>

            </div>
            <div id='HowToTextArea'>
                <HowToText />
            </div>
        </section>

    </>
}