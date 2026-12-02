import { Workspace } from "@/components/workspace";

export default async function WorkspacePage({ searchParams }: { searchParams: Promise<{ view?: string; demo?: string }> }) {
  const params = await searchParams;
  return <Workspace initialView={params.view} showDemo={params.demo === "1"} />;
}
