export const VoiceVisualizer = () => {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [isListening, setIsListening] = useState(false);

  useEffect(() => {
    const canvas = canvasRef.current;
    const ctx = canvas.getContext("2d");
    const audioContext = new(window.AudioContext || window.webkitAudioContext)();
    const analyser = audioContext.createAnalyser();
    analyser.fftSize = 256;
    const dataArray = new Uint8Array(analyser.frequencyBinCount);

    canvas.width = canvas.clientWidth;
    canvas.height = canvas.clientHeight;

    const draw = () => {
      requestAnimationFrame(draw);
      analyser.getByteFrequencyData(dataArray);
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      ctx.fillStyle = isListening ? "#ffa502" : "#00d4aa";
      ctx.beginPath();
      for (let i = 0; i < dataArray.length; i++) {
        const barWidth = (canvas.width / dataArray.length) * 2;
        const barHeight = (dataArray[i] / 256) * canvas.height / 2;
        ctx.rect(i * barWidth, canvas.height / 2 - barHeight / 2, barWidth, barHeight);
      }
      ctx.fill();
    };

    const audioTrack = navigator.mediaDevices.getUserMedia({ audio: true });
    const stream = audioContext.createMediaStreamSource(audioTrack);
    stream.connect(analyser);

    draw();

    return () => {
      stream.disconnect();
      analyser.disconnect();
      audioContext.close();
    };
  }, [isListening]);

  return <canvas ref={canvasRef} className="voice-canvas" />;
};

