import ChatWorkspace from "@/components/ChatWorkspace";

interface ThreadPageProps {
  params: Promise<{ threadId: string }>;
}

export default async function ThreadPage({ params }: ThreadPageProps) {
  const { threadId } = await params;
  return <ChatWorkspace routeThreadId={threadId} />;
}
