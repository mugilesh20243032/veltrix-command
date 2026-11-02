import logging
from llm.model_loader import get_llm

logger = logging.getLogger(__name__)

class ResumeAgent:
    """
    Analyzes resumes for ATS compatibility and identifies skill gaps.
    """
    def __init__(self):
        self.llm = get_llm("planner")

    def evaluate_resume(self, resume_text: str, target_job_description: str) -> str:
        """
        Compares a resume against a job description.
        """
        logger.info("ResumeAgent evaluating ATS compatibility.")
        
        prompt = f"""
        Act as an expert ATS (Applicant Tracking System) and HR Recruiter.
        Evaluate this resume against the target job description.
        Identify missing skills, ATS format issues, and provide recommendations.
        
        Resume:
        {resume_text}
        
        Job:
        {target_job_description}
        """
        
        # Replace with self.llm.invoke(prompt)
        analysis = "Simulated ATS match score: 85%. Missing skills: Docker, Kubernetes."
        return analysis
