type Plan = {
  name: string
  price: string
  period: string
  description: string
  features: string[]
  highlight: boolean
}

const plans: Plan[] = [
  {
    name: 'Free',
    price: '$0',
    period: 'forever',
    description: 'Perfect for personal projects and trying out AskTheDocs.',
    features: [
      'Up to 5 documents',
      '50 questions per month',
      'PDF and TXT support',
      'Basic chat interface',
    ],
    highlight: false,
  },
  {
    name: 'Pro',
    price: '$9.99',
    period: 'per month',
    description: 'For power users who need more capacity and advanced features.',
    features: [
      'Unlimited documents',
      'Unlimited questions',
      'PDF, DOCX, and TXT support',
      'Conversation history',
      'Document preview panel',
      'Priority processing',
    ],
    highlight: true,
  },
  {
    name: 'Enterprise',
    price: 'Custom',
    period: 'contact us',
    description: 'For teams and organizations with advanced security and scale needs.',
    features: [
      'Everything in Pro',
      'Team collaboration',
      'SSO / SAML authentication',
      'Dedicated infrastructure',
      'SLA guarantee',
      'Priority support',
    ],
    highlight: false,
  },
]

export default function PricingPage() {
  return (
    <div className="max-w-5xl mx-auto px-8 py-16 overflow-y-auto">
      <div className="text-center mb-12">
        <h1 className="text-3xl font-bold text-gray-900 mb-3">Proposed plans</h1>
        <p className="text-gray-500">These plans are a design concept. The demo has no billing or subscriptions.</p>
      </div>

      <div className="grid gap-6 md:grid-cols-3">
        {plans.map(plan => (
          <div
            key={plan.name}
            className={`relative flex flex-col rounded-2xl border p-6 ${
              plan.highlight
                ? 'border-indigo-600 bg-indigo-600 text-white shadow-xl'
                : 'border-gray-200 bg-white text-gray-900'
            }`}
          >
            <p className={`text-sm font-semibold mb-1 ${plan.highlight ? 'text-indigo-200' : 'text-indigo-600'}`}>
              {plan.name}
            </p>
            <div className="flex items-end gap-1 mb-1">
              <span className="text-3xl font-bold">{plan.price}</span>
              {plan.price !== 'Custom' && (
                <span className={`text-sm mb-1 ${plan.highlight ? 'text-indigo-200' : 'text-gray-400'}`}>
                  /{plan.period}
                </span>
              )}
            </div>
            {plan.price === 'Custom' && (
              <span className={`text-sm ${plan.highlight ? 'text-indigo-200' : 'text-gray-400'}`}>{plan.period}</span>
            )}
            <p className={`text-sm mt-2 mb-5 ${plan.highlight ? 'text-indigo-100' : 'text-gray-500'}`}>
              {plan.description}
            </p>

            <ul className="space-y-2.5 flex-1">
              {plan.features.map(f => (
                <li key={f} className={`flex items-start gap-2 text-sm ${plan.highlight ? 'text-white' : 'text-gray-700'}`}>
                  <svg className={`w-4 h-4 mt-0.5 flex-shrink-0 ${plan.highlight ? 'text-indigo-200' : 'text-indigo-600'}`} fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2.5}>
                    <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
                  </svg>
                  {f}
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>

    </div>
  )
}
