import { useLayoutEffect, useRef } from 'react'
import { FileText, ShieldCheck } from 'lucide-react'

const policies = {
  privacy: {
    title: 'Privacy Policy',
    Icon: ShieldCheck,
    intro: 'AskTheDocs uses your files and questions to find relevant passages and generate answers with citations.',
    sections: [
      ['Your account', 'We store your email address and a password hash to authenticate you. Your browser stores a sign-in token in local storage. Log out on shared devices. We use request information such as IP addresses to limit repeated sign-in attempts.'],
      ['Files and conversations', 'We store uploaded files on the backend and keep filenames, extracted text, numerical representations of passages, questions, answers and source references in the database. This lets you search documents and return to earlier chats.'],
      ['Hosting and AI providers', 'Vercel hosts the website, Render runs the backend and Supabase hosts the database. We send extracted document text and questions to OpenAI to create numerical representations for search. OpenAI receives your question and selected excerpts to generate an answer. If that request fails, Google Gemini may receive the question and excerpts instead.'],
      ['Gmail and account emails', 'AskTheDocs requests permission to send account emails, such as password reset links, from its dedicated Gmail account. Google processes the recipient address and message for delivery. The send-only permission does not allow us to read your inbox. You do not need to connect Gmail to use AskTheDocs.'],
      ['Group sharing', 'Other group members can see your membership email and access files you share with the group. Removing a shared file from a group cannot recall copies or answers that members already saved.'],
      ['Retention and deletion', 'You can delete your uploads in Documents and remove conversations in Chat. Deleting a file does not erase text already included in saved conversations. Original files may become unavailable after a server restart even when indexed text remains. Contact us to request access, corrections or account deletion.'],
    ],
  },
  terms: {
    title: 'Terms of Service',
    Icon: FileText,
    intro: 'These terms apply when you use AskTheDocs to upload files, ask questions or share documents with a group.',
    sections: [
      ['Your account', 'Use an email address you control. Keep your sign-in details private and contact us if you suspect someone else has accessed your account.'],
      ['Your documents', 'You keep your rights to your material. By uploading it, you allow AskTheDocs and its providers to store and process it to provide the service, including search, answer generation and group sharing you choose. Only upload or share material you have permission to use. Avoid confidential or sensitive personal information.'],
      ['Acceptable use', 'Do not upload malicious files, attempt to access other accounts or private documents, bypass usage limits or disrupt the service. We may restrict access to prevent abuse.'],
      ['Answers and citations', 'Generated answers may be incomplete or incorrect. A citation points to a retrieved passage, but that passage may not support every claim. Check the original document before relying on an answer.'],
      ['Availability', 'AskTheDocs is a portfolio project. Features and usage limits may change, and service interruptions or file loss can occur. Keep your own copy of every original document.'],
    ],
  },
}

export default function PolicyPage({ kind }: { kind: keyof typeof policies }) {
  const { title, Icon, intro, sections } = policies[kind]
  const article = useRef<HTMLElement>(null)
  useLayoutEffect(() => {
    const previous = document.title
    document.title = title + ' | AskTheDocs'
    article.current?.scrollIntoView({ block: 'start' })
    return () => { document.title = previous }
  }, [title])

  return (
    <article ref={article} className="mx-auto w-full max-w-3xl shrink-0 px-6 py-10 sm:py-16">
      <header className="border-b border-[#ceddd6] pb-7">
        <div className="flex items-center gap-2 text-sm text-indigo-700">
          <Icon size={19} aria-hidden="true" />
          Updated <time dateTime="2026-12-19">December 19, 2026</time>
        </div>
        <h1 className="my-4 text-3xl font-semibold sm:text-4xl">{title}</h1>
        <p className="text-lg leading-7">{intro}</p>
      </header>
      {sections.map(([heading, body]) => (
        <section key={heading} className="mt-8">
          <h2 className="mb-2 text-xl font-bold">{heading}</h2>
          <p className="leading-7 text-[#40554e]">{body}</p>
        </section>
      ))}
      <p className="mt-9 border-t border-[#ceddd6] pt-6">
        Questions? Contact AskTheDocs at{' '}
        <a className="text-indigo-700 underline underline-offset-4" href="mailto:imaniespk99@gmail.com">imaniespk99@gmail.com</a>.
      </p>
    </article>
  )
}
