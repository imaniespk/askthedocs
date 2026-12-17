import { useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import {
  ArrowUpRight,
  CloudUpload,
  FileText,
  X,
  ArrowRight,
  BookOpen,
  MessagesSquare,
  Layers,
  Files,
} from 'lucide-react'
import toast from 'react-hot-toast'
import client from '../api/client'
import { usePendingUpload } from '../upload'

const examples = [
  {
    title: 'National Parks Guide',
    kind: 'PDF',
    topic: 'Travel',
    lines: [
      [
        'When is the best time to visit?',
        'September offers quieter trails and mild weather.',
        'By September, summer crowds have thinned and daytime temperatures remain mild. Higher trails may close after the first snowfall.',
      ],
      [
        'What should I pack?',
        'Bring layers, water and a paper map.',
        'A day pack should contain warm layers, two liters of water, and a paper map. Phone reception is limited beyond the visitor center.',
      ],
    ],
  },
  {
    title: 'Research Proposal',
    kind: 'DOCX',
    topic: 'Academic',
    lines: [
      [
        'What is the research question?',
        'The study asks whether urban tree cover reduces summer heat.',
        'We aim to quantify how neighborhood canopy cover affects street-level temperatures during summer heat waves.',
      ],
      [
        'How will data be collected?',
        'Sensors will measure temperature across twelve neighborhoods.',
        'The team will place sensors in twelve neighborhoods and record temperatures every fifteen minutes.',
      ],
    ],
  },
  {
    title: 'Product Team Notes',
    kind: 'TXT',
    topic: 'Meeting',
    lines: [
      [
        'What decisions were made?',
        'The team chose to release search first and postpone tags.',
        'Decision: ship the new search experience this month. Move custom tags to the next release.',
      ],
      [
        'Who owns the next steps?',
        'Maya owns design and Jordan owns testing.',
        'Maya will finalize the search layout on Tuesday. Jordan will run accessibility checks on Friday.',
      ],
    ],
  },
]
function Sample({ sample }: { sample: (typeof examples)[number] }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [index, setIndex] = useState(0)
  const [, answer, source] = sample.lines[index]
  return (
    <>
      <button className="example" onClick={() => dialog.current?.showModal()}>
        <span className={'filemark ' + sample.kind}>
          <FileText size={23} />
        </span>
        <span>
          <b>{sample.title}</b>
          <small>
            {sample.kind} · {sample.topic}
          </small>
        </span>
        <ArrowUpRight size={18} />
      </button>
      <dialog ref={dialog} className="sample" aria-label={sample.title}>
        <button className="float-right" aria-label="Close sample" onClick={() => dialog.current?.close()}>
          <X />
        </button>
        <small>Sample Q&amp;A · {sample.kind}</small>
        <h2>{sample.title}</h2>
        {sample.lines.map(([question], i) => (
          <button className="question" key={question} aria-pressed={index === i} onClick={() => setIndex(i)}>
            {question}
            <ArrowRight size={16} />
          </button>
        ))}
        <section aria-live="polite">
          <p>{answer}</p>
          <blockquote>
            <b>Source excerpt</b>
            {source}
          </blockquote>
        </section>
      </dialog>
    </>
  )
}
export default function HomePage() {
  const navigate = useNavigate()
  const signed = Boolean(localStorage.getItem('token'))
  const { setFile } = usePendingUpload()
  const picker = useRef<HTMLInputElement>(null)
  const [drag, setDrag] = useState(false)
  const { data: stats } = useQuery({
    queryKey: ['stats'],
    enabled: signed,
    queryFn: () => client.get('/auth/me/stats').then((r) => r.data),
  })
  function choose(files: FileList | null) {
    if (!files?.length) return
    if (files.length !== 1 || !/\.(pdf|txt|docx)$/i.test(files[0].name))
      return toast.error('Choose one PDF, DOCX or TXT file.')
    setFile(files[0])
    navigate(signed ? '/documents' : '/login')
  }
  return (
    <div className="home">
      <section className="valley">
        <h1>
          Ask your <em>documents.</em>
        </h1>
        <p>Get answers from your files, with sources you can check.</p>
        <input
          hidden
          type="file"
          ref={picker}
          accept=".pdf,.txt,.docx"
          onChange={(e) => {
            choose(e.target.files)
            e.target.value = ''
          }}
        />
        <button
          className={'drop ' + (drag ? 'drag' : '')}
          onClick={() => picker.current?.click()}
          onDragOver={(e) => {
            e.preventDefault()
            setDrag(true)
          }}
          onDragLeave={() => setDrag(false)}
          onDrop={(e) => {
            e.preventDefault()
            setDrag(false)
            choose(e.dataTransfer.files)
          }}
        >
          <CloudUpload size={36} strokeWidth={1.6} />
          <strong>{drag ? 'Drop your document here' : 'Drag and drop a document'}</strong>
          <span>
            or <u>browse files</u>
          </span>
          <small>PDF, DOCX or TXT · Up to 10 MB</small>
        </button>
        {signed && (
          <Link className="action" to="/documents">
            My documents <ArrowRight size={16} />
          </Link>
        )}
      </section>
      <section className="samples">
        <h2>{signed ? 'Your workspace' : 'Try a sample document'}</h2>
        {signed && stats ? (
          <div className="counts">
            {[
              [Files, 'Uploads', stats.documents_uploaded],
              [BookOpen, 'Questions', stats.questions_asked],
              [Layers, 'Chunks', stats.total_chunks],
              [MessagesSquare, 'Chats', stats.conversations],
            ].map(([Icon, label, value]) => (
              <Link to={label === 'Uploads' || label === 'Chunks' ? '/documents' : '/chat'} key={label}>
                <Icon size={20} />
                <b>{value}</b>
                {label}
              </Link>
            ))}
          </div>
        ) : (
          <div className="examples">
            {examples.map((sample) => (
              <Sample key={sample.kind} sample={sample} />
            ))}
          </div>
        )}
      </section>
    </div>
  )
}
